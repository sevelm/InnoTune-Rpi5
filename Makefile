CC ?= cc
CFLAGS ?= -O2
SRC := rootfs/var/www/src
OUT := build

HELPERS := playmonitor mpdvolplay ttsvolplay alsa_open sendUDP \
           mc_sender mc_listener \
           gpio/readCoding gpio/mutecard gpio/fanreg
TARGETS := $(addprefix $(OUT)/,$(HELPERS))

.PHONY: all
all: $(TARGETS)

$(OUT)/playmonitor $(OUT)/alsa_open: LIBS := -lasound
$(OUT)/mpdvolplay $(OUT)/ttsvolplay: LIBS := -lasound -lmpdclient
$(OUT)/sendUDP: LIBS := -lmpdclient
$(OUT)/gpio/readCoding $(OUT)/gpio/mutecard $(OUT)/gpio/fanreg: LIBS := -lwiringPi -pthread

$(OUT)/mpdvolplay: image/central-player/mpdvolplay.c
$(filter-out $(OUT)/mpdvolplay,$(TARGETS)): $(OUT)/%: $(SRC)/%.c

$(TARGETS):
	@mkdir -p $(@D)
	$(CC) $(CPPFLAGS) $(CFLAGS) $(LDFLAGS) -o $@ $< $(LIBS) $(LDLIBS)
