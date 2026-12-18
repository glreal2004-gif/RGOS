/* Host test: the evdev pad (RG35XX H, ...) is translated into the normalised RG OS pad, so the fixed
 * button/axis indices in retroarch.cfg are right whatever codes the kernel driver reports.
 * Build with -DRGOS_DEVICE_RG35XXH (see run.sh). */
#define main rgos_launcher_main
#include "../../../work/rgos-frontend/launcher.c"
#undef main

#include <fcntl.h>

static int bad;
static void check(int ok, const char *what)
{
    printf("%s: %s\n", ok ? "ok  " : "FAIL", what);
    if (!ok) bad++;
}
static int tmp_fd;
static off_t rd_pos;

static void ev(int type, int code, int val)
{
    struct input_event e;
    memset(&e, 0, sizeof e);
    e.type = (unsigned short)type; e.code = (unsigned short)code; e.value = val;
    uin_ev_passthrough(0, &e);
}
static void key(int code, int val) { ev(EV_KEY, code, val); ev(EV_SYN, SYN_REPORT, 0); }
static void abs_(int code, int val) { ev(EV_ABS, code, val); ev(EV_SYN, SYN_REPORT, 0); }

/* everything the virtual pad emitted since the last call, as "T:C:V " triples without SYN */
static void drain(char *out, size_t n)
{
    struct input_event e;
    size_t k = 0;
    out[0] = 0;
    while (pread(tmp_fd, &e, sizeof e, rd_pos) == (ssize_t)sizeof e) {
        rd_pos += sizeof e;
        if (e.type == EV_SYN) continue;
        k += (size_t)snprintf(out + k, n - k, "%d:%x:%d ", e.type, e.code, e.value);
    }
}

static void expect(const char *what, const char *want)
{
    char got[256];
    drain(got, sizeof got);
    int ok = !strcmp(got, want);
    printf("%s: %s%s\n", ok ? "ok  " : "FAIL", what, ok ? "" : " (got/want below)");
    if (!ok) { printf("   got : '%s'\n   want: '%s'\n", got, want); bad++; }
}

#define K(c, v) "1:" #c ":" #v " "

int main(void)
{
    /* Device discovery must accept D-pad-only input nodes, not just the node carrying sticks
     * and face buttons. This is how some H700 kernels split the physical controls. */
    unsigned long keybits[(KEY_MAX + 8 * sizeof(unsigned long)) / (8 * sizeof(unsigned long))] = {0};
    unsigned long absbits[(ABS_MAX + 8 * sizeof(unsigned long)) / (8 * sizeof(unsigned long))] = {0};
    keybits[BTN_DPAD_UP / (8 * sizeof(unsigned long))] |= 1UL << (BTN_DPAD_UP % (8 * sizeof(unsigned long)));
    check(evdev_is_pad_caps("anbernic-dpad", keybits, absbits), "recognise a separate BTN_DPAD-only device");
    memset(keybits, 0, sizeof keybits); memset(absbits, 0, sizeof absbits);
    absbits[ABS_HAT0X / (8 * sizeof(unsigned long))] |= 1UL << (ABS_HAT0X % (8 * sizeof(unsigned long)));
    absbits[ABS_HAT0Y / (8 * sizeof(unsigned long))] |= 1UL << (ABS_HAT0Y % (8 * sizeof(unsigned long)));
    check(evdev_is_pad_caps("anbernic-hat", keybits, absbits), "recognise a separate hat-only device");

    char tmpl[] = "/tmp/evpadXXXXXX";
    tmp_fd = mkstemp(tmpl);
    unlink(tmpl);
    uin_fd = tmp_fd;
    strcpy(ev_name[0], "test pad");
    ev_is_pad[0] = 1;
    int axes[] = {ABS_X, ABS_Y, ABS_RX, ABS_RY};
    for (size_t i = 0; i < 4; i++) { ev_abs_min[0][axes[i]] = 0; ev_abs_max[0][axes[i]] = 4095; ev_abs_center[0][axes[i]] = 2048; ev_abs_flat[0][axes[i]] = 0; ev_abs_valid[0][axes[i]] = 1; }

    /* buttons keep their code: joydev order SOUTH 0 EAST 1 NORTH 2 WEST 3 TL 4 TR 5 TL2 6 TR2 7 SELECT 8 START 9 */
    key(BTN_SELECT, 1); key(BTN_SELECT, 0);
    expect("select press/release", "1:13a:1 1:13a:0 ");
    key(BTN_EAST, 1); key(BTN_EAST, 2); key(BTN_EAST, 0);
    expect("A (east) once, auto-repeat ignored", "1:131:1 1:131:0 ");

    /* stick clicks, mode and anything unknown must not turn into another button */
    key(BTN_THUMBL, 1); key(BTN_THUMBL, 0); key(BTN_THUMBR, 1); key(BTN_THUMBR, 0); key(BTN_MODE, 1); key(BTN_MODE, 0);
    key(BTN_C, 1); key(BTN_Z, 1);
    expect("stick clicks / mode / unknown buttons are dropped", "");

    /* d-pad from a hat, from BTN_DPAD_* and from KEY_* */
    abs_(ABS_HAT0X, -1); abs_(ABS_HAT0X, 0);
    abs_(ABS_HAT0Y, 1); abs_(ABS_HAT0Y, 0);
    expect("hat d-pad", "1:222:1 1:222:0 1:221:1 1:221:0 ");
    key(BTN_DPAD_UP, 1); key(BTN_DPAD_UP, 0);
    key(KEY_RIGHT, 1); key(KEY_RIGHT, 0);
    expect("BTN_DPAD_* and KEY_* d-pad", "1:220:1 1:220:0 1:223:1 1:223:0 ");
    abs_(ABS_HAT0X, -1); key(BTN_DPAD_LEFT, 1); key(BTN_DPAD_LEFT, 0);
    expect("two sources for one direction: stays pressed", "1:222:1 ");
    abs_(ABS_HAT0X, 0);
    expect("...until the last one is released", "1:222:0 ");

    /* sticks: device range -> +-STICK_MAX, dead zone, flips */
    abs_(ABS_X, 4095); abs_(ABS_X, 2048);
    expect("left stick full right then centre", "3:0:32767 3:0:0 ");
    abs_(ABS_RY, 0);
    expect("right stick full up", "3:4:-32767 ");
    abs_(ABS_RY, 2048);
    abs_(ABS_Y, 2100);
    expect("small deflection stays inside the dead zone", "3:4:0 ");
    flip_x = 1; abs_(ABS_X, 4095); flip_x = 0;
    expect("Settings > Controller flip X", "3:0:-32767 ");
    abs_(ABS_X, 2048);
    drain((char[256]){0}, 256);

    /* L2 / R2 as analog triggers (no right stick on ABS_RX/RY would make them a stick instead) */
    ev_abs_min[0][ABS_Z] = 0; ev_abs_max[0][ABS_Z] = 255; ev_abs_valid[0][ABS_Z] = 1;
    abs_(ABS_Z, 255); abs_(ABS_Z, 0);
    expect("ABS_Z is L2 when the pad has a right stick", "1:138:1 1:138:0 ");

    /* The first-boot mapper can swap physical button codes without changing RetroArch's virtual layout. */
    evmap[0] = BTN_EAST; evmap[1] = BTN_SOUTH; /* swap the physical A/B positions */
    key(BTN_SOUTH, 1); key(BTN_SOUTH, 0);
    expect("calibrated button code", "1:131:1 1:131:0 ");
    evmap[0] = BTN_SOUTH; evmap[1] = BTN_EAST;

    /* The stick mapper can select a different source axis and reverse its polarity. */
    ev_axis_map[0] = ABS_Y; ev_axis_sign[0] = -1;
    abs_(ABS_Y, 4095);
    expect("calibrated stick axis and polarity", "3:0:-32767 ");
    ev_axis_map[0] = ABS_X; ev_axis_sign[0] = 1;
    abs_(ABS_Y, 2048);
    drain((char[256]){0}, 256);

    /* uin_release forgets everything */
    key(BTN_START, 1);
    uin_release();
    key(BTN_START, 0);
    drain((char[256]){0}, 256);
    key(BTN_START, 1); key(BTN_START, 0);
    expect("pad state is clean after uin_release", "1:13b:1 1:13b:0 ");

    printf(bad ? "evdev pad translation: %d FAILED\n" : "evdev pad translation: ok\n", bad);
    return bad ? 1 : 0;
}
