/*
 *  Small program to oben Audio Device to solve the problem of the popping noise at beginning and end of playing
 *  Written by SE, heavily based on code found at:
 *  http://www.alsa-project.org/alsa-doc/alsa-lib/_2test_2pcm_min_8c-example.html
 */

#include <alsa/asoundlib.h>
#include <stdio.h>
#include <stdlib.h>
int LOOP01 = 1;

// Prototypes:
snd_pcm_t *Audio_openDevice();

int main( int argc, char *argv[] )
{
        while ( LOOP01 == 1 )  {

	printf("Versuche Device zu oeffnen: %s\n", argv[1]);

	// Configure Output Device
	snd_pcm_t *handle = Audio_openDevice(argv[1]);



              sleep ( 3600 );
       }

	return 0;
}



// Open the PCM audio output device and configure it.
// Returns a handle to the PCM device; needed for other actions.
snd_pcm_t *Audio_openDevice(char* Name_Device)
{
	snd_pcm_t *handle;


	// Open the PCM output
	int err = snd_pcm_open(&handle, Name_Device, SND_PCM_STREAM_PLAYBACK, 0);
	if (err < 0) {
		printf("Play-back open error: %s\n", snd_strerror(err));
		exit(EXIT_FAILURE);
	}

	// Configure parameters of PCM output
//	err = snd_pcm_set_params(handle,
//			SND_PCM_FORMAT_S16_LE,
//			SND_PCM_ACCESS_RW_INTERLEAVED,
//			NUM_CHANNELS,
//			SAMPLE_RATE,
//			1,			// Allow software resampling
//			50000);		// 0.05 seconds per buffer
//	if (err < 0) {
//		printf("Play-back configuration error: %s\n", snd_strerror(err));
//		exit(EXIT_FAILURE);
//	}

	return handle;
}



