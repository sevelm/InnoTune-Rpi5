/*******************************************************************************
 *                                  INFO
 *
 * Filename :    mpdvolplay.c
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
 *  This program reduces the master volume of other audio sources while an mpd
 *  audio file is played.
 *  The volumes are read from a settings file and are set before playback,
 *  plays the requested mpd playlist and afterwards the original volume is
 *  restored.
 *
 *                                 NOTES
 *
 *  compile with: gcc -o mpdvolplay mpdvolplay.c -lasound -lmpdclient
 *  run with: ./mpdvolplay 1
 *
 *  To control the volume of splitted amp the volume value is separated by a
 *  semicolon like : left_vol;right_vol
 *
 ******************************************************************************/

#include <alsa/asoundlib.h>
#include <alsa/mixer.h>
#include <mpd/client.h>
#include <stdio.h>
#include <unistd.h>
#include <stdlib.h>
#include <string.h>

/*
Set alsa volume for specific sound card.
*/
long SetAlsaVolume(int volume, char* devicePrefix, char* hwPrefix, int nr) {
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
  Program reads the mpd settings, sets the alsa volume controls, plays the mpd
  playlist and sets the alsa volume controls back to normal.
*/
int main(int argc, char *argv[]) {
    if (argc != 2) {
        fprintf(stderr, "Usage: %s PLAYLIST_ID (starting at 1)\n", argv[0]);
        return 2;
    }
    char *argument_end = NULL;
    long playlist_id = strtol(argv[1], &argument_end, 10);
    if (!argv[1][0] || *argument_end || playlist_id < 1 || playlist_id > 1000) {
        fprintf(stderr, "Invalid playlist ID\n");
        return 2;
    }
    int START_NR = (int)playlist_id;
    long result;
    long* read;
    long SQ_AIR_VOLUME = 100;
    long VOL_MPD[10] = {0};
    long VOL_MPD_LI[10] = {0};
    long VOL_MPD_RE[10] = {0};
    char MPD_TITLE[1024];

    int nr = 0;
    START_NR = ((START_NR * 12) - 11);

	//Read squeezelite and airplay/spotify volume
    read = ReadtxtInt(START_NR + 1, "/opt/innotune/settings/mpdvolplay.txt");
    if (max(read) >= 0) {
        SQ_AIR_VOLUME = max(read) + 1;
    }
    free(read);

    for (nr = 0; nr < 10; nr++) {
		//Read volume from playerXX
        read = ReadtxtInt((START_NR + 2 + nr), "/opt/innotune/settings/mpdvolplay.txt");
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

	//Read the mpd playlist name
    FILE *fp = fopen("/opt/innotune/settings/mpdvolplay.txt", "r");
    if (!fp) { perror("mpdvolplay.txt"); return 1; }
    for (int i = 0; i < START_NR; i++) {
        if (!fgets(MPD_TITLE, sizeof MPD_TITLE, fp)) {
            fclose(fp);
            fprintf(stderr, "Playlist ID not configured\n");
            return 2;
        }
    }
    fclose(fp);
    MPD_TITLE[strcspn(MPD_TITLE, "\r\n")] = '\0';
    if (!MPD_TITLE[0]) { fprintf(stderr, "Playlist name is empty\n"); return 2; }

	//set volume
    for (nr = 0; nr < 10; nr++) {
        //mpd volume control of playerXX
        result = SetAlsaVolume(VOL_MPD[nr], "mpd_", "hw:", nr + 1);
        printf("Result: %li, nr: %i\n", result, nr);
        //mpd volume control of playerXX left
        result = SetAlsaVolume(VOL_MPD_LI[nr], "mpdli_", "hw:", nr + 1);
        printf("Result: %li, nr-li: %i\n", result, nr);
        //mpd volume control of playerXX right
        result = SetAlsaVolume(VOL_MPD_RE[nr], "mpdre_", "hw:", nr + 1);
        printf("Result: %li, nr-re: %i\n", result, nr);
    }

    printf("Wert von SQAIR: %li\n", SQ_AIR_VOLUME);
    printf("Wert von MPD: %li\n", VOL_MPD[1]);
    printf("Wert von MPDLI: %li\n", VOL_MPD_LI[1]);
    printf("Wert von MPDRE: %li\n", VOL_MPD_RE[1]);

	//reduce master volume control for airplay/spotify, squeezelite, etc.
    int SOFT_VOL_DOWN = 100;
    nr = 0;
    do {
        //SOFT_VOL_DOWN = 0;
        SOFT_VOL_DOWN = SOFT_VOL_DOWN - 2;
        if (SOFT_VOL_DOWN < 0) {
            SOFT_VOL_DOWN = 0;
        }

        for (nr = 0; nr < 10; nr++) {
            if (VOL_MPD[nr] != 0) {
                result = SetAlsaVolume(SOFT_VOL_DOWN, "MuteIfMPD_", "hw:", nr + 1);
            }
            if (VOL_MPD_LI[nr] != 0) {
                result = SetAlsaVolume(SOFT_VOL_DOWN, "MuteIfMPDli_", "hw:", nr + 1);
            }
            if (VOL_MPD_RE[nr] != 0) {
                result = SetAlsaVolume(SOFT_VOL_DOWN, "MuteIfMPDre_", "hw:", nr + 1);
            }
        }
        usleep(10000);
    } while (SOFT_VOL_DOWN > SQ_AIR_VOLUME);

	//mpd start
    int COUNT = 0;
    const char *TITLE = MPD_TITLE;
    struct mpd_status *status = NULL;
    struct mpd_connection *conn = NULL;
    conn = mpd_connection_new("localhost", 6600, 0);
    if (conn == NULL) {
        printf("cant connect to mpd\n");
        return 1;
    }

    mpd_run_clear(conn);
    mpd_run_load(conn, TITLE);
    mpd_run_play(conn);

    int COUNTER02 = 1;
    while (COUNTER02 == 1) {
        usleep(250000);
        struct mpd_status *status = NULL;
        struct mpd_connection *conn = NULL;
        conn = mpd_connection_new("localhost", 6600, 0);
        status = mpd_run_status(conn);
        enum mpd_state playstate = mpd_status_get_state(status);

        if (playstate != MPD_STATE_PLAY) {
            COUNTER02 = 0;
        }
        mpd_connection_free(conn);
    }
    mpd_connection_free(conn);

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

    return 0;
}
