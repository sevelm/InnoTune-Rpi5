/* InnoTune Zentralplayer · Alexander und Severin Elmecker, Julian Hoerbst.
 * Keep the original 12-line presets (title, background, ten L/R levels).
 * A web request waits for the MPD start but not for the end of playback.
 */
#include <alsa/asoundlib.h>
#include <mpd/client.h>
#include <fcntl.h>
#include <signal.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/file.h>
#include <unistd.h>

#define PRESETS "/opt/innotune/settings/mpdvolplay.txt"
#define LOCK "/run/innotune-mpdvolplay.lock"
#define PORT 6600
#define ZONES 10

static volatile sig_atomic_t stopped;
static void interrupt(int sig) { stopped = sig; }

static int percent(const char *s) {
    long v = strtol(s, NULL, 10);
    return v >= 0 && v <= 100 ? (int)v : 0;
}

static int levels[ZONES][3];
static int background;
static char title[1024];

static bool read_preset(int id) {
    FILE *f = fopen(PRESETS, "r");
    if (!f) return false;
    bool ok = false;
    char line[1024];
    if (flock(fileno(f), LOCK_SH)) goto done;
    for (int i = 0; i < (id-1)*12; ++i)
        if (!fgets(line, sizeof line, f)) goto done;
    if (!fgets(title, sizeof title, f)) goto done;
    title[strcspn(title, "\r\n")] = 0;
    if (!*title || !fgets(line, sizeof line, f)) goto done;
    background = line[0] == '-' ? 100 : percent(line);
    for (int i = 0; i < ZONES; ++i) {
        if (!fgets(line, sizeof line, f)) goto done;
        char *right = strchr(line, '/');
        int l = percent(line), r = right ? percent(right+1) : l;
        levels[i][0] = l > r ? l : r;
        levels[i][1] = l;
        levels[i][2] = r;
    }
    ok = true;
done:
    fclose(f);
    return ok;
}

// Keep one handle per card during a fade, avoiding hundreds of mixer opens.
static snd_mixer_t *cards[ZONES];
static snd_mixer_elem_t *duck[ZONES][3];
static long saved[ZONES][3][2];
static const snd_mixer_selem_channel_id_t ch[] = {SND_MIXER_SCHN_FRONT_LEFT, SND_MIXER_SCHN_FRONT_RIGHT};

static snd_mixer_elem_t *control(int i, int j, const char *prefix) {
    const char *side[] = {"", "li", "re"};
    char name[64];
    snprintf(name, sizeof name, "%s%s_%02d", prefix, side[j], i+1);
    snd_mixer_selem_id_t *sid;
    snd_mixer_selem_id_alloca(&sid);
    snd_mixer_selem_id_set_index(sid, 0);
    snd_mixer_selem_id_set_name(sid, name);
    return snd_mixer_find_selem(cards[i], sid);
}

static bool setup(void) {
    bool found = false;
    for (int i = 0; i < ZONES; ++i) {
        char name[48];
        snprintf(name, sizeof name, "/proc/asound/sndc%02d", i+1);
        if (access(name, F_OK)) continue;
        snprintf(name, sizeof name, "hw:sndc%02d", i+1);
        snd_mixer_t *m = NULL;
        if (snd_mixer_open(&m, 0) < 0) continue;
        cards[i] = m;
        if (snd_mixer_attach(m, name) < 0 || snd_mixer_selem_register(m, NULL, NULL) < 0 ||
            snd_mixer_load(m) < 0) continue;
        for (int j = 0; j < 3; ++j) {
            snd_mixer_elem_t *level = control(i, j, "mpd");
            if (!level) continue;
            long min, max;
            if (snd_mixer_selem_get_playback_volume_range(level, &min, &max) < 0 ||
                snd_mixer_selem_set_playback_volume_all(level, min+(max-min)*levels[i][j]/100) < 0)
                return false;
            found = true;
            if (!levels[i][j] || background == 100) continue;
            snd_mixer_elem_t *mute = control(i, j, "MuteIfMPD");
            if (!mute) continue;
            for (int c = 0; c < 2; ++c) {
                if (snd_mixer_selem_has_playback_channel(mute, ch[c]) &&
                    snd_mixer_selem_get_playback_volume(mute, ch[c], &saved[i][j][c]) < 0)
                    return false;
            }
            duck[i][j] = mute;
        }
    }
    return found;
}

static void fade(bool down) {
    int steps = (101 - background) / 2;
    for (int step = 1; step <= steps; ++step) {
        if (down && stopped) return;
        int progress = down ? step : (stopped ? 0 : steps-step);
        for (int i = 0; i < ZONES; ++i) for (int j = 0; j < 3; ++j) {
            snd_mixer_elem_t *m = duck[i][j];
            if (!m) continue;
            long min, max;
            if (snd_mixer_selem_get_playback_volume_range(m, &min, &max) < 0) continue;
            long goal = min+(max-min)*background/100;
            for (int c = 0; c < 2; ++c) {
                long orig = saved[i][j][c];
                if (goal < orig && snd_mixer_selem_has_playback_channel(m, ch[c]))
                    snd_mixer_selem_set_playback_volume(m, ch[c], orig-(orig-goal)*progress/steps);
            }
        }
        if (!progress) break;
        usleep(10000);
    }
}

static void close_mixers(void) {
    for (int i = 0; i < ZONES; ++i)
        if (cards[i]) snd_mixer_close(cards[i]);
}

static bool playlist_exists(struct mpd_connection *conn) {
    if (!mpd_send_list_playlist_meta(conn, title)) return false;
    struct mpd_song *song = mpd_recv_song(conn);
    if (!song) return false;
    mpd_song_free(song);
    return mpd_response_finish(conn);
}

// The child owns the open mixer handles and lock until the song ends.
// Close all three HTTP streams, including sudo's output pipe.
static void finish_in_background(void) {
    int fd = open("/dev/null", O_RDWR);
    if (fd < 0) return;
    pid_t pid = fork();
    if (pid > 0) _exit(0);
    if (pid == 0) {
        setsid();
        for (int n = 0; n < 3; n++) dup2(fd, n);
    }
    if (fd > 2) close(fd);
}

int main(int argc, char **argv) {
    if (argc != 2) return 2;
    char *end;
    long id = strtol(argv[1], &end, 10);
    if (*end || id < 1 || id > 1000) return 2;
    struct sigaction action = {.sa_handler = interrupt};
    sigemptyset(&action.sa_mask);
    sigaction(SIGTERM, &action, NULL);
    sigaction(SIGINT, &action, NULL);
    int lock = open(LOCK, O_CREAT | O_RDWR | O_CLOEXEC | O_NOFOLLOW, 0600);
    if (lock < 0 || flock(lock, LOCK_EX) || !read_preset((int)id)) return 1;
    struct mpd_connection *conn = mpd_connection_new("127.0.0.1", PORT, 1500);
    int rc = 1;
    if (stopped) goto done;
    if (!conn || mpd_connection_get_error(conn) || !playlist_exists(conn) || !setup()) goto done;
    fade(true);
    if (stopped || !mpd_run_clear(conn) || !mpd_run_load(conn, title) || !mpd_run_play(conn)) goto restore;
    rc = 0;
    finish_in_background();
    while (!stopped) {
        usleep(200000);
        struct mpd_status *status = mpd_run_status(conn);
        if (!status) break;
        enum mpd_state state = mpd_status_get_state(status);
        mpd_status_free(status);
        if (state != MPD_STATE_PLAY) break;
    }
restore:
    fade(false);
done:
    if (conn) mpd_connection_free(conn);
    close_mixers();
    close(lock);
    return rc;
}
