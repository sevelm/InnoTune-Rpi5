#include <errno.h>
#include <unistd.h>
/*******************************************************************************
 *                                  INFO
 *
 * Filename :    ttsvolplay.c
 * Directory:    /var/www/src/
 * Created  :    24.08.2017 (initial git commit)
 * Edited   :    29.07.2020
 * Company  :    InnoTune elektrotechnik Severin Elmecker
 * Email    :    office@innotune.at
 * Website  :    https://innotune.at/
 * Git      :    https://github.com/sevelm/InnoTune/
 * Authors  :    Severin Elmecker
 *               Alexander Elmecker
 *               Julian Hoerbst
 *
 *                              DESCRIPTION
 *
 *  This program reduces the master volume of other audio sources while an tts
 *  audio file is played with the mpd.
 *  The volumes are read from a settings file and are set before playback,
 *  plays the requested mpd playlist and afterwards the original volume is
 *  restored.
 *
 *                                 NOTES
 *
 *  compile with: gcc -o ttsvolplay ttsvolplay.c -lasound -lmpdclient
 *  run with: ./ttsvolplay "name_of_audio_file"
 *
 *  To control the volume of splitted amp the volume value is separated by a
 *  semicolon like : left_vol;right_vol
 *
 ******************************************************************************/

#include <alsa/asoundlib.h>
#include <alsa/mixer.h>
#include <mpd/client.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/time.h>

/*
Set alsa volume for specific sound card.
*/
long SetAlsaVolume(int volume, char* devicePrefix, char* hwPrefix, int nr) {
    char card_path[64];
    snprintf(card_path, sizeof card_path, "/proc/asound/sndc%02d", nr);
    if (access(card_path, F_OK) != 0) return -ENODEV;
    long result = -1;
    long getvol;
    long min, max;
    snd_mixer_t *handle;
    snd_mixer_selem_id_t *sid;

    char device[32];
    char hw[16];

    sprintf(device, "%s%02d", devicePrefix, nr);
    //sndc prefix for soundcard name
    sprintf(hw, "%ssndc%02d", hwPrefix, nr);

    snd_mixer_open(&handle, 0);
    result = snd_mixer_attach(handle, hw);
    if (result != 0) {
        sprintf(hw, "%s%d", hwPrefix, nr);
        result = snd_mixer_attach(handle, hw);
    }
    snd_mixer_selem_register(handle, NULL, NULL);
    snd_mixer_load(handle);
    snd_mixer_selem_id_alloca(&sid);
    snd_mixer_selem_id_set_index(sid, 0);
    snd_mixer_selem_id_set_name(sid, device);
    snd_mixer_elem_t* elem = snd_mixer_find_selem(handle, sid);
    if (elem != NULL && handle != NULL){
        snd_mixer_selem_get_playback_volume_range(elem, &min, &max);
        snd_mixer_selem_set_playback_volume_all(elem, volume * max / 100);
    }
    snd_mixer_close(handle);
    return result;
}

/*
Reads a integer value from a specific line of a file.
*/
long* ReadtxtInt(int position, char* pfad) {
    long *result = malloc(2 * sizeof(long));
    if (!result) { perror("malloc"); exit(1); }
    result[0] = result[1] = -1;
    FILE *fp = fopen(pfad, "r");
    if (!fp) return result;
    char line[1024] = "";
    for (int i = 0; i < position; i++) {
        if (!fgets(line, sizeof line, fp)) { fclose(fp); return result; }
    }
    fclose(fp);
    char *right = strchr(line, '/');
    result[0] = atol(line);
    result[1] = right ? atol(right + 1) : result[0];
    return result;
}

/*
Replaces a '\n' with a '\0'
*/
void chomp(char *str) {
    size_t p = strlen(str);
    str[p - 1] = '\0';
}

/*
Returns the highes value from a list of values
*/
long max(long *values) {
    return values[0] > values[1] ? values[0] : values[1];
}

/*
  Program reads the mpd settings, sets the alsa volume controls, plays the
  audio file from a path with the mpd and sets the alsa volume controls back to
  normal.
*/
int main(int argc, char *argv[]) {
    if (argc != 2 || !argv[1][0] || strchr(argv[1], '/')) {
        fprintf(stderr, "Usage: %s TTS_FILE_NAME_WITHOUT_MP3\n", argv[0]);
        return 2;
    }
    //test values for execution time measurement
    struct timeval tval_before, tval_result;
    struct timeval tval_after, tval_after_vol, tval_after_play, tval_after_stop;
    gettimeofday(&tval_before, NULL);

    char* TTS_TITLE = argv[1];
    long result;
    long* read;
    long SQ_AIR_VOLUME = 100;
    long VOL_MPD[10] = {0};
    long VOL_MPD_LI[10] = {0};
    long VOL_MPD_RE[10] = {0};
    char MPD_TITLE[1024];

    printf("Wert von Title: %s\n", TTS_TITLE);

    int nr = 0;

    //read volume of squeezelite and airplay/spotify
    read = ReadtxtInt (1, "/opt/innotune/settings/voiceoutput/voiceoutputvol.txt");
    if (max(read) >= 0) {
        SQ_AIR_VOLUME = max(read)+1;
    }
    free(read);

    for (nr = 0; nr < 10; nr++) {
        //read volume from playerXX
        read = ReadtxtInt((2 + nr), "/opt/innotune/settings/voiceoutput/voiceoutputvol.txt");
        if (max(read) >= 0) {
            VOL_MPD[nr] = max(read);
        }
        if (read[0] >= 0) {
            VOL_MPD_LI[nr] = read[0];
        }
        if (read[1] >= 0) {
            VOL_MPD_RE[nr] = read[1];
        }
        free(read);
    }

    printf("Wert von SQAIR: %li\n", SQ_AIR_VOLUME);
    printf("Wert von MPD: %li\n", VOL_MPD[2]);
    printf("Wert von MPDLI: %li\n", VOL_MPD_LI[2]);
    printf("Wert von MPDRE: %li\n", VOL_MPD_RE[2]);

	//set tts volume
    for (nr = 0; nr < 10; nr++) {
        //mpd volume control playerXX
        result = SetAlsaVolume(VOL_MPD[nr], "mpd_", "hw:", nr + 1);
        //mpd volume control playerXX left
        result = SetAlsaVolume(VOL_MPD_LI[nr], "mpdli_", "hw:", nr + 1);
        //mpd volume control playerXX right
        result = SetAlsaVolume(VOL_MPD_RE[nr], "mpdre_", "hw:", nr + 1);
	}

    gettimeofday(&tval_after, NULL);
    timersub(&tval_after, &tval_before, &tval_result);
    printf("Time elapsed (VOL): %ld.%06ld s\n", (long int) tval_result.tv_sec, (long int) tval_result.tv_usec);

    //reduce master volume control for airplay/spotify, squeezelite, etc.
    int SOFT_VOL_DOWN = 100;
    do {
        SOFT_VOL_DOWN = SOFT_VOL_DOWN - 4;
        if (SOFT_VOL_DOWN < 0) {
            SOFT_VOL_DOWN = 0;
        }

        for (nr = 0; nr < 10; nr++) {
            if (VOL_MPD[nr] != 0) {
                result = SetAlsaVolume (SOFT_VOL_DOWN, "MuteIfMPD_", "hw:", nr + 1);
            }
            if (VOL_MPD_LI[nr] != 0) {
                result = SetAlsaVolume (SOFT_VOL_DOWN, "MuteIfMPDli_", "hw:", nr + 1);
            }
            if (VOL_MPD_RE[nr] != 0) {
                result = SetAlsaVolume (SOFT_VOL_DOWN, "MuteIfMPDre_", "hw:", nr + 1);
            }
        }
        usleep(5000);
    } while (SOFT_VOL_DOWN > SQ_AIR_VOLUME);

    gettimeofday(&tval_after_vol, NULL);
    timersub(&tval_after_vol, &tval_before, &tval_result);
    printf("Time elapsed (FAD): %ld.%06ld s\n", (long int) tval_result.tv_sec, (long int) tval_result.tv_usec);

    // Play a normal music-library URI, avoiding file:// permission restrictions.
    int playback_result = 0;
    const char *prefix = "Soundfiles/tts/";
    size_t path_length = strlen(prefix) + strlen(argv[1]) + 5;
    char *tts_uri = malloc(path_length);
    if (!tts_uri) { perror("malloc"); return 1; }
    snprintf(tts_uri, path_length, "%s%s.mp3", prefix, argv[1]);
    struct mpd_connection *conn = mpd_connection_new("localhost", 6600, 10000);
    if (!conn) {
        fprintf(stderr, "Cannot connect to MPD\n");
        playback_result = 1;
    } else if (mpd_connection_get_error(conn) != MPD_ERROR_SUCCESS ||
               !mpd_run_clear(conn) || !mpd_run_add(conn, tts_uri) || !mpd_run_play(conn)) {
        fprintf(stderr, "MPD playback failed: %s\n", mpd_connection_get_error_message(conn));
        playback_result = 1;
    } else {
        while (1) {
            usleep(100000);
            struct mpd_status *status = mpd_run_status(conn);
            if (!status) {
                fprintf(stderr, "MPD status failed: %s\n", mpd_connection_get_error_message(conn));
                playback_result = 1;
                break;
            }
            enum mpd_state state = mpd_status_get_state(status);
            const char *error = mpd_status_get_error(status);
            if (error) { fprintf(stderr, "MPD output failed: %s\n", error); playback_result = 1; }
            mpd_status_free(status);
            if (playback_result || state != MPD_STATE_PLAY) break;
        }
    }
    if (conn) mpd_connection_free(conn);
    free(tts_uri);

    gettimeofday(&tval_after_play, NULL);
    timersub(&tval_after_play, &tval_after_vol, &tval_result);
    printf("Time elapsed (PLA): %ld.%06ld s\n", (long int) tval_result.tv_sec, (long int) tval_result.tv_usec);

	//mpd end
    mpd_kein_play:
    do {
        SQ_AIR_VOLUME = SQ_AIR_VOLUME + 2;
        if (SQ_AIR_VOLUME > 100) {
            SQ_AIR_VOLUME = 100;
        }

        for (nr = 0; nr < 10; nr++) {
            //master volume control for airplay/spotify, squeezelite, etc.
            if (VOL_MPD[nr] != 0) {
                result = SetAlsaVolume(SQ_AIR_VOLUME, "MuteIfMPD_", "hw:", nr + 1);
            }
            if (VOL_MPD_LI[nr] != 0) {
                result = SetAlsaVolume(SQ_AIR_VOLUME, "MuteIfMPDli_", "hw:", nr + 1);
            }
            if (VOL_MPD_RE[nr] != 0) {
                result = SetAlsaVolume(SQ_AIR_VOLUME, "MuteIfMPDre_", "hw:", nr + 1);
            }
        }
        usleep(10000);
    } while (SQ_AIR_VOLUME < 100);

    FILE *f = fopen("/opt/innotune/settings/voiceoutput/current_tts.txt", "w");
    if (f != NULL) {
        fprintf(f, "0");
        fclose(f);
    }

    gettimeofday(&tval_after_stop, NULL);
    timersub(&tval_after_stop, &tval_after_play, &tval_result);
    printf("Time elapsed (FAD): %ld.%06ld s\n", (long int) tval_result.tv_sec, (long int) tval_result.tv_usec);

    return playback_result;
}
