/* Build 3724492 asks for CDN checkpoints on HTTPS port 443 even in the
 * portable 8443 profile. Only change the destination of loopback TCP
 * connections from the selected Proton session. No listener or TLS proxy. */
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <string.h>
#include <unistd.h>

typedef int (*connect_fn)(int, const struct sockaddr *, socklen_t);

static int game_process(void) {
    /* Wine can open a socket on behalf of the client in wineserver. */
    char name[32] = {0};
    int file = open("/proc/self/comm", O_RDONLY | O_CLOEXEC);
    if (file < 0) return 0;
    ssize_t n = read(file, name, sizeof(name) - 1);
    close(file);
    return n > 0 && (!strcmp(name, "exefile.exe\n") ||
                     !strcmp(name, "wineserver\n") ||
                     !strcmp(name, "wineserver64\n"));
}

int connect(int fd, const struct sockaddr *address, socklen_t length) {
    const int saved = errno;
    connect_fn next = (connect_fn)dlsym(RTLD_NEXT, "connect");
    if (!next) { errno = ENOSYS; return -1; }
    struct sockaddr_in local;
    struct sockaddr_in6 mapped;
    const struct sockaddr *target = address;
    if (address && length == sizeof(local) && address->sa_family == AF_INET) {
        memcpy(&local, address, sizeof(local));
        if (local.sin_addr.s_addr == htonl(INADDR_LOOPBACK) && local.sin_port == htons(443)) {
            local.sin_port = htons(8443);
            target = (const struct sockaddr *)&local;
        }
    } else if (address && length == sizeof(mapped) && address->sa_family == AF_INET6) {
        static const unsigned char loopback[16] = {0,0,0,0,0,0,0,0,0,0,255,255,127,0,0,1};
        memcpy(&mapped, address, sizeof(mapped));
        if (mapped.sin6_port == htons(443) &&
            !memcmp(&mapped.sin6_addr, loopback, sizeof(loopback))) {
            mapped.sin6_port = htons(8443);
            target = (const struct sockaddr *)&mapped;
        }
    }
    if (target != address) {
        int kind = 0;
        socklen_t size = sizeof(kind);
        if (getsockopt(fd, SOL_SOCKET, SO_TYPE, &kind, &size) ||
            kind != SOCK_STREAM || !game_process()) target = address;
    }
    errno = saved;
    return next(fd, target, length);
}
