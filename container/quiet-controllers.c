/* While SplitSteam's menu is open, Steam and games see a controller that nobody touches.
 *
 * start-steam.sh loads this into Steam and all it starts. It changes what they read from a
 * controller's raw file (hidraw), as long as the broker keeps the file QUIET there. The rest of
 * each report stays, such as the clock: Steam drops a controller that falls silent. Without this,
 * the file would have to go away, and many games never notice that a controller came back.
 *
 * The broker looks for this library in all programs that have a raw file open. So it knows if it
 * can keep the file there, and QUIET_KINDS there has the same controllers as quiet_report here.
 * The places in the reports are from hid-playstation.c and hid-steam.c in Linux.
 */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <linux/hidraw.h>
#include <stdint.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <unistd.h>

#define QUIET "/dev/input/quiet"

typedef ssize_t (*read_function)(int, void *, size_t);

static uint32_t crc32(uint32_t crc, const uint8_t *data, size_t size)
{
    while (size--) {
        crc ^= *data++;
        for (int bit = 0; bit < 8; bit++)
            crc = crc >> 1 ^ (crc & 1 ? 0xEDB88320 : 0);
    }
    return crc;
}

/* Over Bluetooth, the last four bytes have to fit the others. */
static void sign(uint8_t *data, size_t size)
{
    const uint8_t seed = 0xA1;
    uint32_t crc = ~crc32(crc32(0xFFFFFFFF, &seed, 1), data, size - 4);

    for (int byte = 0; byte < 4; byte++)
        data[size - 4 + byte] = crc >> 8 * byte;
}

/* Lies still and level. 16-bit numbers, the lowest byte first. */
static void rest(uint8_t *gyro, uint8_t *accel, int up, int one_g)
{
    memset(gyro, 0, 6);
    memset(accel, 0, 6);
    accel[2 * up + 1] = one_g >> 8;
}

/* PS5 controllers. data is what comes after the header. */
static void quiet_ps5(uint8_t *data)
{
    memset(data, 0x80, 4);    /* sticks */
    memset(data + 4, 0, 2);   /* triggers */
    data[7] = 8;              /* no direction, no button */
    memset(data + 8, 0, 3);
    rest(data + 15, data + 21, 1, 8192);
    data[32] |= 0x80;         /* no finger */
    data[36] |= 0x80;
}

/* PS4 controllers, and the short reports that PS5 ones also send over Bluetooth. */
static void quiet_buttons_ps4(uint8_t *data)
{
    memset(data, 0x80, 4);
    data[4] = 8;
    data[5] = 0;
    data[6] &= 0xFC;          /* the rest is a counter */
    memset(data + 7, 0, 2);
}

static void quiet_ps4(uint8_t *data, int touches)
{
    quiet_buttons_ps4(data);
    rest(data + 12, data + 18, 1, 8192);
    for (int touch = 0; touch < touches; touch++) {
        data[33 + 9 * touch + 1] |= 0x80;
        data[33 + 9 * touch + 5] |= 0x80;
    }
}

/* The Steam Controller of 2026. 0x47 has another clock, and one more for the touchpads. */
static void quiet_steam(uint8_t *data)
{
    memset(data + 2, 0, 16);  /* buttons, triggers, sticks */
    if (data[0] == 0x47)
        memset(data + 20, 0, 12);
    else
        memset(data + 18, 0, 12);
    rest(data + 40, data + 34, 2, 16384);
}

/* Returns 1 if this controller is known. */
int quiet_report(unsigned vendor, unsigned product, uint8_t *data, size_t size)
{
    int ps5 = product == 0x0CE6 || product == 0x0DF2;

    if (vendor == 0x28DE && product >= 0x1302 && product <= 0x1305) {
        if (size >= 46 && (data[0] == 0x42 || data[0] == 0x45 || data[0] == 0x47))
            quiet_steam(data);
        return 1;
    }
    if (vendor != 0x054C || !(ps5 || product == 0x05C4 || product == 0x09CC || product == 0x0BA0))
        return 0;
    if (data[0] == 0x01 && size == 64) {
        if (ps5)
            quiet_ps5(data + 1);
        else
            quiet_ps4(data + 1, 3);
    } else if (data[0] == 0x01 && size >= 10) {
        quiet_buttons_ps4(data + 1);
    } else if (size == 78 && ps5 && data[0] == 0x31) {
        quiet_ps5(data + 2);
        sign(data, size);
    } else if (size == 78 && !ps5 && data[0] == 0x11) {
        quiet_ps4(data + 3, 4);
        sign(data, size);
    }
    return 1;
}

static void filter(int fd, void *buffer, ssize_t size)
{
    int before = errno;
    struct stat info;
    struct hidraw_devinfo device;

    if (size > 0 && !fstat(fd, &info) && S_ISCHR(info.st_mode)
            && !ioctl(fd, HIDIOCGRAWINFO, &device) && !access(QUIET, F_OK))
        quiet_report((uint16_t)device.vendor, (uint16_t)device.product, buffer, size);
    errno = before;
}

static ssize_t real_read(int fd, void *buffer, size_t count)
{
    static read_function found;

    if (!found)
        found = (read_function)dlsym(RTLD_NEXT, "read");
    return found(fd, buffer, count);
}

ssize_t read(int fd, void *buffer, size_t count)
{
    ssize_t size = real_read(fd, buffer, count);

    filter(fd, buffer, size);
    return size;
}

/* What the compiler makes of read() in some programs. */
ssize_t __read_chk(int fd, void *buffer, size_t count, size_t room)
{
    if (count > room)
        __builtin_trap();
    return read(fd, buffer, count);
}
