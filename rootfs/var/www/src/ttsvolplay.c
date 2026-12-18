/* InnoTune TTS · Severin und Alexander Elmecker, Julian Hoerbst
 * One short-lived process per announcement. No background service.
 */
#include <alsa/asoundlib.h>
#include <mpd/client.h>
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/file.h>
#include <time.h>
#include <unistd.h>

#define ZONES 10
#define LOCK_PATH "/run/innotune-tts"
#define VOLUME_FILE "/opt/innotune/settings/voiceoutput/voiceoutputvol.txt"
#define MPD_PORT 6600

static volatile sig_atomic_t interrupted;
static int playback_lock;
static unsigned generation;

static void cancel(int sig) { interrupted = sig; }

static bool cancelled(void) {
    unsigned current = 0;
    ssize_t n = pread(playback_lock, &current, sizeof current, 0);
    return interrupted || n < 0 || current != generation;
}

// An urgent call changes the generation and takes the next turn. The active
// player stops its own track, restores its mixers, then releases the lock.
static bool take_turn(bool urgent) {
    int gate = open(LOCK_PATH ".gate", O_CREAT | O_RDWR | O_CLOEXEC | O_NOFOLLOW, 0600);
    playback_lock = open(LOCK_PATH ".lock", O_CREAT | O_RDWR | O_CLOEXEC | O_NOFOLLOW, 0600);
    if (gate < 0 || playback_lock < 0) return false;
    for (;;) {
        if (interrupted || flock(gate, LOCK_EX) ||
            pread(playback_lock, &generation, sizeof generation, 0) < 0) return false;
        if (urgent) {
            ++generation;
            if (pwrite(playback_lock, &generation, sizeof generation, 0) != sizeof generation ||
                flock(playback_lock, LOCK_EX)) return false;
            break;
        }
        if (!flock(playback_lock, LOCK_EX | LOCK_NB)) break;
        // A normal request waiting on an urgent one must not block a new urgent request.
        if (errno != EWOULDBLOCK || flock(gate, LOCK_UN)) return false;
        usleep(30000);
    }
    close(gate);
    return !interrupted;
}

typedef struct {
    snd_ctl_t *card;
    snd_ctl_elem_value_t *value;
    long saved[2], max;
    unsigned channels;
    int target;
    bool duck, changed;
} Control;
static snd_ctl_t *cards[ZONES];
static Control controls[ZONES * 6];
static int count;

static snd_ctl_t *card_for(int i) {
    char name[32];
    snprintf(name, sizeof name, "/proc/asound/sndc%02d", i+1);
    if (access(name, F_OK)) return NULL;
    snprintf(name, sizeof name, "hw:sndc%02d", i+1);
    if (!cards[i] && snd_ctl_open(&cards[i], name, 0) < 0) return NULL;
    return cards[i];
}

// Both mono pairs and stereo devices use integer softvol controls. Keep the
// exact original values for each channel and open each sound card just once.
static bool capture(snd_ctl_t *card, const char *base, const char *side, int i, int target, bool duck) {
    char name[48];
    snprintf(name, sizeof name, "%s%s_%02d", base, side, i+1);
    snd_ctl_elem_info_t *info;
    snd_ctl_elem_info_alloca(&info);
    snd_ctl_elem_info_set_interface(info, SND_CTL_ELEM_IFACE_MIXER);
    snd_ctl_elem_info_set_name(info, name);
    if (snd_ctl_elem_info(card, info) < 0 ||
        snd_ctl_elem_info_get_type(info) != SND_CTL_ELEM_TYPE_INTEGER) return false;
    Control *c = &controls[count];
    c->channels = snd_ctl_elem_info_get_count(info);
    c->max = snd_ctl_elem_info_get_max(info);
    if (!c->channels || c->channels > 2 || c->max <= 0 ||
        snd_ctl_elem_value_malloc(&c->value) < 0) return false;
    snd_ctl_elem_value_set_numid(c->value, snd_ctl_elem_info_get_numid(info));
    if (snd_ctl_elem_read(card, c->value) < 0) {
        snd_ctl_elem_value_free(c->value);
        return false;
    }
    for (unsigned j = 0; j < c->channels; ++j)
        c->saved[j] = snd_ctl_elem_value_get_integer(c->value, j);
    c->card = card;
    c->duck = duck;
    c->target = target;
    ++count;
    return true;
}

static int master(int i) {
    snd_ctl_t *card = card_for(i);
    if (!card || (!capture(card, "squeeze", "li", i, 0, false) &&
                  !capture(card, "squeeze", "", i, 0, false))) return 3;
    Control *c = &controls[0];
    printf("%ld\n", (100 * c->saved[0] + c->max - 1) / c->max);
    snd_ctl_elem_value_free(c->value);
    snd_ctl_close(card);
    return 0;
}

static int levels[ZONES + 1][2];
static bool read_levels(const char *arg) {
    FILE *f = arg ? NULL : fopen(VOLUME_FILE, "r");
    if (!arg && !f) return false;
    for (int i = 0; i <= ZONES; ++i) {
        char line[64] = "";
        if (f) {
            if (fgets(line, sizeof line, f)) line[strcspn(line, "\r\n")] = 0;
            arg = line;
        }
        for (int ch = 0; ch < 2; ++ch) {
            char *end;
            long v = strtol(arg, &end, 10);
            if (!f && (end == arg || v < 0 || v > 100)) return false;
            levels[i][ch] = v < 0 || v > 100 ? 0 : (int)v;
            arg = end;
            if (!ch && *arg == '/') { ++arg; continue; }
            if (!ch) levels[i][1] = levels[i][0];
            break;
        }
        if (!f && *arg != (i == ZONES ? '\0' : ',')) return false;
        if (!f && *arg) ++arg;
    }
    if (f) fclose(f);
    return true;
}

static void setup_mixers(void) {
    const char *sides[] = {"", "li", "re"};
    for (int i = 0; i < ZONES; ++i) {
        snd_ctl_t *card = card_for(i);
        if (!card) continue;
        int l = levels[i+1][0], r = levels[i+1][1];
        int targets[] = {l > r ? l : r, l, r};
        for (int j = 0; j < 3; ++j) {
            if (capture(card, "mpd", sides[j], i, targets[j], false) && targets[j])
                capture(card, "MuteIfMPD", sides[j], i, levels[0][0], true);
        }
    }
}

static bool apply_mix(bool duck, int percent) {
    bool ok = true;
    for (int i = 0; i < count; ++i) {
        Control *c = &controls[i];
        if (c->duck != duck) continue;
        long target = c->max * c->target / 100;
        for (unsigned ch = 0; ch < c->channels; ++ch) {
            long delta = target - c->saved[ch];
            if (duck && delta > 0) delta = 0;
            snd_ctl_elem_value_set_integer(c->value, ch, c->saved[ch] + delta * percent / 100);
        }
        if (snd_ctl_elem_write(c->card, c->value) < 0) ok = false;
        else c->changed = percent != 0;
    }
    return ok;
}

static bool fade(bool down) {
    int steps = (100 - levels[0][0]) / (down ? 4 : 2) + 1;
    bool ok = true;
    for (int i = 1; i <= steps; ++i) {
        if (down && cancelled()) return false;
        int percent = down ? i * 100 / steps : 100 - i * 100 / steps;
        if (!down && cancelled()) percent = 0;
        if (!apply_mix(true, percent)) ok = false;
        if (!percent) break;
        usleep(down ? 5000 : 10000);
    }
    return ok;
}

static void close_mixers(void) {
    for (int i = 0; i < count; ++i) snd_ctl_elem_value_free(controls[i].value);
    for (int i = 0; i < ZONES; ++i) if (cards[i]) snd_ctl_close(cards[i]);
}

// Another MPD command may have taken over while speech was playing. Undo
// only our own values, leaving any newly selected playlist's mix intact.
static void restore_untouched(void) {
    for (int i = 0; i < count; ++i) {
        Control *c = &controls[i];
        if (!c->changed) continue;
        long last[2];
        for (unsigned j = 0; j < c->channels; ++j)
            last[j] = snd_ctl_elem_value_get_integer(c->value, j);
        if (snd_ctl_elem_read(c->card, c->value) < 0) continue;
        for (unsigned j = 0; j < c->channels; ++j)
            if (snd_ctl_elem_value_get_integer(c->value, j) == last[j])
                snd_ctl_elem_value_set_integer(c->value, j, c->saved[j]);
        snd_ctl_elem_write(c->card, c->value);
    }
}

static bool indexed(struct mpd_connection *conn, const char *uri) {
    if (!mpd_send_list_meta(conn, uri)) return false;
    struct mpd_entity *item = mpd_recv_entity(conn);
    bool found = item && mpd_entity_get_type(item) == MPD_ENTITY_TYPE_SONG;
    if (item) mpd_entity_free(item);
    if (!mpd_response_finish(conn)) {
        if (mpd_connection_get_error(conn) == MPD_ERROR_SERVER &&
            mpd_connection_get_server_error(conn) == MPD_SERVER_ERROR_NO_EXIST)
            mpd_connection_clear_error(conn);
        return false;
    }
    return found;
}

static bool ensure_indexed(struct mpd_connection *conn, const char *uri, bool fresh) {
    if (!fresh && indexed(conn, uri)) return true;
    if (mpd_connection_get_error(conn) != MPD_ERROR_SUCCESS) return false;
    unsigned job = fresh ? mpd_run_rescan(conn, uri) : mpd_run_update(conn, uri);
    if (!job) return false;
    for (int i = 0; i < 100 && !cancelled(); ++i) {
        usleep(50000);
        struct mpd_status *s = mpd_run_status(conn);
        if (!s) return false;
        unsigned active = mpd_status_get_update_id(s);
        mpd_status_free(s);
        if (!active || active > job) return indexed(conn, uri);
    }
    return false;
}

static struct mpd_connection *connect_mpd(void) {
    struct mpd_connection *conn = mpd_connection_new("127.0.0.1", MPD_PORT, 2500);
    if (conn && mpd_connection_get_error(conn) != MPD_ERROR_SUCCESS) {
        mpd_connection_free(conn);
        conn = NULL;
    }
    return conn;
}

static bool play(const char *uri, bool fresh) {
    bool ok = false, mixed = false, started = false, external = false, paused = false;
    int id = -1;
    struct mpd_status *before = NULL;
    struct mpd_connection *conn = connect_mpd();
    if (!conn || !ensure_indexed(conn, uri, fresh) || cancelled()) goto cleanup;
    before = mpd_run_status(conn);
    if (!before) goto cleanup;

    // Append a temporary track. Never clear another player's MPD playlist.
    id = mpd_run_add_id(conn, uri);
    if (id < 0 || !mpd_run_repeat(conn, false) ||
        !mpd_run_single_state(conn, MPD_SINGLE_ON) ||
        !mpd_run_consume_state(conn, MPD_CONSUME_OFF)) goto cleanup;
    if (mpd_status_get_state(before) == MPD_STATE_PLAY) {
        paused = mpd_run_pause(conn, true);
        if (!paused) goto cleanup;
    }
    setup_mixers();
    mixed = true;
    if (!count || !apply_mix(false, 100) || !fade(true) || cancelled()) goto cleanup;
    started = mpd_run_play_id(conn, id);
    if (!started) goto cleanup;
    struct timespec begin, now;
    clock_gettime(CLOCK_MONOTONIC, &begin);
    while (!cancelled()) {
        usleep(80000);
        struct mpd_status *s = mpd_run_status(conn);
        if (!s) break;
        enum mpd_state state = mpd_status_get_state(s);
        bool failed = mpd_status_get_error(s) != NULL;
        unsigned duration = mpd_status_get_total_time(s);
        external = state != MPD_STATE_STOP && mpd_status_get_song_id(s) != id;
        mpd_status_free(s);
        if (failed || external) break;
        if (state == MPD_STATE_STOP) { ok = true; break; }
        clock_gettime(CLOCK_MONOTONIC, &now);
        if (state != MPD_STATE_PLAY || now.tv_sec - begin.tv_sec > (duration ? duration + 5 : 120)) break;
    }

cleanup:
    if (id >= 0) {
        if (mpd_connection_get_error(conn) != MPD_ERROR_SUCCESS) {
            mpd_connection_free(conn);
            conn = connect_mpd();
        }
        struct mpd_status *s = conn ? mpd_run_status(conn) : NULL;
        if (s) {
            int current = mpd_status_get_song_id(s);
            if (mpd_status_get_state(s) != MPD_STATE_STOP && current != id && started) external = true;
            if (current == id && !mpd_run_stop(conn)) ok = false;
            mpd_status_free(s);
        }
        if (conn) {
            if (!mpd_run_delete_id(conn, id)) {
                mpd_connection_clear_error(conn);
                ok = false;
            }
            if (!mpd_run_single_state(conn, mpd_status_get_single_state(before)) ||
                !mpd_run_consume_state(conn, mpd_status_get_consume_state(before)) ||
                !mpd_run_repeat(conn, mpd_status_get_repeat(before))) ok = false;
        }
    }
    if (mixed && external) {
        restore_untouched();
    } else if (mixed) {
        if (!apply_mix(false, 0)) ok = false;
        if (!fade(false)) ok = false;
    }
    close_mixers();
    if (!started && paused && conn && !mpd_run_pause(conn, false)) ok = false;
    if (started && !external && conn && mpd_status_get_state(before) != MPD_STATE_STOP) {
        int prior = mpd_status_get_song_id(before);
        if (prior < 0 || !mpd_run_play_id(conn, prior)) ok = false;
        else {
            if (mpd_status_get_total_time(before) &&
                !mpd_run_seek_id_float(conn, prior, mpd_status_get_elapsed_ms(before) / 1000.f)) {
                mpd_connection_clear_error(conn);
                ok = false;
            }
            if (mpd_status_get_state(before) == MPD_STATE_PAUSE && !mpd_run_pause(conn, true))
                ok = false;
        }
    }
    if (before) mpd_status_free(before);
    if (conn) mpd_connection_free(conn);
    return ok || cancelled();
}

int main(int argc, char **argv) {
    if (argc == 3 && !strcmp(argv[1], "--master")) {
        char *end;
        long zone = strtol(argv[2], &end, 10);
        if (*end || zone < 1 || zone > ZONES) return 2;
        return master((int)zone - 1);
    }
    if ((argc != 2 && argc != 5) || !*argv[1] || strpbrk(argv[1], "/\r\n") ||
        strlen(argv[1]) > 245 || !read_levels(argc == 5 ? argv[2] : NULL)) return 2;
    struct sigaction action = {.sa_handler = cancel};
    sigemptyset(&action.sa_mask);
    sigaction(SIGTERM, &action, NULL);
    sigaction(SIGINT, &action, NULL);
    sigaction(SIGHUP, &action, NULL);
    signal(SIGPIPE, SIG_IGN);
    if (!take_turn(argc == 5 && !strcmp(argv[3], "urgent"))) return 1;
    char uri[280];
    snprintf(uri, sizeof uri, "Soundfiles/tts/%s.mp3", argv[1]);
    return play(uri, argc == 5 && !strcmp(argv[4], "update")) ? 0 : 1;
}
