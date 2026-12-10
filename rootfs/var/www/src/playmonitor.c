/*******************************************************************************
 *                                  INFO
 *
 * Filename :    playmonitor.c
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
 *  This program mutes other audio sources (with lower priority) if
 *  airplay/spotify starts to play.
 *
 *                                 NOTES
 *
 *  compile with: gcc -o playmonitor playmonitor.c -lasound
 *  run with: ./playmonitor
 *
 *  To control the volume of splitted amp the volume value is separated by a
 *  semicolon like : left_vol;right_vol
 *
 ******************************************************************************/

#include <alsa/asoundlib.h>
#include <alsa/mixer.h>
#include <stdlib.h>
#include <stdio.h>
#include <unistd.h>

int LOOP01 = 1;
int nr = 0;

/*
Set alsa volume for specific sound card.
*/
long SetAlsaVolume(int volume, char* device, char* hw) {
    snd_mixer_t *handle = NULL;
    snd_mixer_selem_id_t *sid;
    long min, max;
    int result = snd_mixer_open(&handle, 0);
    if (result < 0) return result;
    result = snd_mixer_attach(handle, hw);
    if (result < 0) { snd_mixer_close(handle); return result; }
    snd_mixer_selem_register(handle, NULL, NULL);
    snd_mixer_load(handle);
    snd_mixer_selem_id_alloca(&sid);
    snd_mixer_selem_id_set_index(sid, 0);
    snd_mixer_selem_id_set_name(sid, device);
    snd_mixer_elem_t* elem = snd_mixer_find_selem(handle, sid);
    if (elem) {
        snd_mixer_selem_get_playback_volume_range(elem, &min, &max);
        result = snd_mixer_selem_set_playback_volume_all(elem, volume * max / 100);
    }
    snd_mixer_close(handle);
    return result;
}

/*
Open the PCM audio output device and configure it.
Returns a handle to the PCM device; needed for other actions.
*/
snd_pcm_t *Audio_openDevice(char* Name_Device)
{
	snd_pcm_t *handle;
	// Open the PCM output
	int err = snd_pcm_open(&handle, Name_Device, SND_PCM_STREAM_PLAYBACK, 0);
	if (err < 0) {
		printf("Play-back open error: %s\n", snd_strerror(err));
	}
	return handle;
}

/*
Reads a integer value from a specific line of a file.
*/
long ReadtxtInt(int position, char* pfad) {
    FILE *fp = fopen(pfad, "r");
    if (!fp) return -1;
    char line[1024] = "";
    for (int i=0; i<position; i++) {
        if (!fgets(line, sizeof line, fp)) { fclose(fp); return -1; }
    }
    fclose(fp);
    return atol(line);
}

/*
Sets an error message and exits the program with code 1
*/
void die(char *s) {
    perror(s);
    exit(1);
}

/*

*/
int main(int argc, char *argv[]) {
    long result;
    FILE *out;
    long out_dev[11];
    long play_status[11];
    long play_statusli[11];
    long play_statusre[11];

    //open all audio devices
    nr = 1;
    for (nr = 1; nr < 11; nr++) {
        char dev_setting[256];
        char alsa_dev[256];
        char oac[256];
        long currentoac;

        if (nr < 10) {
            sprintf(dev_setting, "/opt/innotune/settings/settings_player/dev0%d.txt", nr);
            sprintf(alsa_dev, "dmixer0%d", nr);
            sprintf(oac, "/opt/innotune/settings/settings_player/oac/oac0%d.txt", nr);
        } else {
            sprintf(dev_setting, "/opt/innotune/settings/settings_player/dev%d.txt", nr);
            sprintf(alsa_dev, "dmixer%d", nr);
            sprintf(oac, "/opt/innotune/settings/settings_player/oac/oac%d.txt", nr);
        }

        out_dev[nr] = ReadtxtInt(1, dev_setting);
        currentoac = ReadtxtInt(1, oac);
        printf("OUTPUT:%ld \n",out_dev[nr]);
        printf("Open Ch:%ld \n", currentoac);

        if (currentoac == 1 && (out_dev[nr] == 1 || out_dev[nr] == 2)) {
            printf("ALSA:%s \n",alsa_dev);
            snd_pcm_t *handle = Audio_openDevice(alsa_dev);
            printf("Pfad: %s Wert: %ld \n",dev_setting, out_dev[nr]);
        }
    }

    //start loop
    while ( LOOP01 == 1 )  {
        //initialize
        nr = 1;
        for (nr = 1; nr < 11; nr++) {
            play_status[nr] = 0;
            play_statusli[nr] = 0;
            play_statusre[nr] = 0;
        }

        // read state (0 = inactive, 1 = active)
        nr = 1;
        for (nr = 1; nr < 11; nr++) {
            char myfile[256];
            char myfileli[256];
            char myfilere[256];

            if (nr < 10) {
                sprintf(myfile, "/opt/innotune/settings/status_shairplay/status_shairplay0%d.txt", nr);
                sprintf(myfileli, "/opt/innotune/settings/status_shairplay/status_shairplayli0%d.txt", nr);
                sprintf(myfilere, "/opt/innotune/settings/status_shairplay/status_shairplayre0%d.txt", nr);
            } else {
                sprintf(myfile, "/opt/innotune/settings/status_shairplay/status_shairplay%d.txt", nr);
                sprintf(myfileli, "/opt/innotune/settings/status_shairplay/status_shairplayli%d.txt", nr);
                sprintf(myfilere, "/opt/innotune/settings/status_shairplay/status_shairplayre%d.txt", nr);
            }

            out = fopen(myfile, "r");
            fscanf(out, "%ld", &play_status[nr]);
            fclose(out);

            out = fopen(myfileli, "r");
            fscanf(out, "%ld", &play_statusli[nr]);
            fclose(out);

            out = fopen(myfilere, "r");
            fscanf(out, "%ld", &play_statusre[nr]);
            fclose(out);
        }

        // read if airplay/spotify of playerXX is aktive, if so mute other srcs
        nr = 1;
        for (nr = 1; nr < 11; nr++) {
            char regler[256];
            char hw[256];
            char regler_li[256];
            char regler_re[256];

            if (nr < 10) {
                sprintf(regler, "MuteIfAirplay_0%d", nr);
                //added sndc prefix
                sprintf(hw, "hw:sndc0%d", nr);
                sprintf(regler_li, "MuteIfAirplayli_0%d", nr);
                sprintf(regler_re, "MuteIfAirplayre_0%d", nr);
            } else {
                sprintf(regler, "MuteIfAirplay_%d", nr);
                sprintf(hw, "hw:%d", nr);
                sprintf(regler_li, "MuteIfAirplayli_%d", nr);
                sprintf(regler_re, "MuteIfAirplayre_%d", nr);
            }

            if (play_status[nr] == 1) {
                result = SetAlsaVolume(1, regler, hw);
            } else {
                result = SetAlsaVolume(100, regler, hw);
            }

            if (play_statusli[nr] == 1) {
                result = SetAlsaVolume(1, regler_li, hw);
            } else {
                result = SetAlsaVolume(100, regler_li, hw);
            }

            if (play_statusre[nr] == 1) {
                result = SetAlsaVolume(1, regler_re, hw);
            } else {
                result = SetAlsaVolume(100, regler_re, hw);
            }
        }

        sleep(1);
    }

    return 0;
}
