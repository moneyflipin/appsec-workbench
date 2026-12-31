#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <limits.h>
#include <signal.h>
#include <stdarg.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/file.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <sys/wait.h>
#include <unistd.h>

#if !defined(__x86_64__)
#error The portable release targets Linux x86_64/AMD64; use an AMD64 cross compiler.
#endif

#ifndef SAST_VERSION
#define SAST_VERSION "dev"
#endif
#ifndef SAST_ARCH
#define SAST_ARCH "linux-amd64"
#endif

/* Packed little-endian footer; produced by scripts/build_portable.py. */
struct __attribute__((packed)) payload {
    char magic[16];
    uint64_t busy_offset, busy_size, root_offset, root_size;
    unsigned char digest[32];
};

static void fail(const char *format, ...) {
    va_list args;
    fputs("sast-sentinel: ", stderr);
    va_start(args, format);
    vfprintf(stderr, format, args);
    va_end(args);
    fputc('\n', stderr);
    exit(2);
}

static void format_path(char *out, const char *format, ...) {
    va_list args;
    va_start(args, format);
    int n = vsnprintf(out, PATH_MAX, format, args);
    va_end(args);
    if (n < 0 || n >= PATH_MAX) fail("Path is too long");
}

static void make_dirs(const char *path) {
    char buffer[PATH_MAX];
    format_path(buffer, "%s", path);
    for (char *p = buffer + 1; *p; ++p) {
        if (*p != '/') continue;
        *p = '\0';
        if (mkdir(buffer, 0700) && errno != EEXIST) fail("Cannot create %s: %s", buffer, strerror(errno));
        *p = '/';
    }
    if (mkdir(buffer, 0700) && errno != EEXIST) fail("Cannot create %s: %s", buffer, strerror(errno));
}

static void copy_range(int input, int output, uint64_t offset, uint64_t size) {
    if (lseek(input, (off_t)offset, SEEK_SET) < 0) fail("Cannot seek bundled payload");
    char buffer[131072];
    while (size) {
        size_t request = size < sizeof buffer ? (size_t)size : sizeof buffer;
        ssize_t n = read(input, buffer, request);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) fail("Truncated bundled payload");
        for (ssize_t done = 0; done < n;) {
            ssize_t written = write(output, buffer + done, (size_t)(n - done));
            if (written < 0 && errno == EINTR) continue;
            if (written <= 0) fail("Cannot unpack bundle: %s", strerror(errno));
            done += written;
        }
        size -= (uint64_t)n;
    }
}

static bool exists(const char *path) { return access(path, F_OK) == 0; }

static int wait_child(pid_t child) {
    int status;
    while (waitpid(child, &status, 0) < 0) {
        if (errno != EINTR) fail("Cannot wait for extractor: %s", strerror(errno));
    }
    return WIFEXITED(status) ? WEXITSTATUS(status) : 128 + WTERMSIG(status);
}

static void json_string(const char *text) {
    putchar('"');
    for (const unsigned char *p = (const unsigned char *)text; *p; ++p) {
        if (*p == '"' || *p == '\\') putchar('\\');
        if (*p < 32) printf("\\u%04x", *p); else putchar(*p);
    }
    putchar('"');
}

int main(int argc, char **argv) {
    int self = open("/proc/self/exe", O_RDONLY | O_CLOEXEC);
    if (self < 0) fail("Cannot open /proc/self/exe: %s", strerror(errno));
    struct stat st;
    struct payload payload;
    if (fstat(self, &st) || st.st_size < (off_t)sizeof payload ||
        pread(self, &payload, sizeof payload, st.st_size - (off_t)sizeof payload) != (ssize_t)sizeof payload)
        fail("Missing portable payload; build with scripts/build_portable.py");
    uint64_t end = (uint64_t)st.st_size - sizeof payload;
    if (memcmp(payload.magic, "SAST_BUNDLE_V1\0\0\0", 16) || !payload.busy_size || !payload.root_size ||
        payload.busy_offset > end || payload.busy_size > end - payload.busy_offset ||
        payload.root_offset != payload.busy_offset + payload.busy_size ||
        payload.root_size > end - payload.root_offset || payload.root_offset + payload.root_size != end)
        fail("Invalid or truncated portable payload");
    char hash[65];
    for (int i = 0; i < 32; ++i) snprintf(hash + i * 2, 3, "%02x", payload.digest[i]);
    char base[PATH_MAX], cache[PATH_MAX], ready[PATH_MAX], lock_path[PATH_MAX];
    const char *override = getenv("SAST_CACHE_DIR"), *xdg = getenv("XDG_CACHE_HOME"), *home = getenv("HOME");
    if (override && override[0] == '/') format_path(base, "%s", override);
    else if (override) fail("SAST_CACHE_DIR must be an absolute path");
    else if (xdg && xdg[0] == '/') format_path(base, "%s/sast-sentinel", xdg);
    else if (home && home[0] == '/') format_path(base, "%s/.cache/sast-sentinel", home);
    else format_path(base, "/tmp/sast-sentinel-%lu", (unsigned long)getuid());
    format_path(cache, "%s/%s-%.16s", base, SAST_ARCH, hash);
    format_path(ready, "%s/.ready", cache);
    if (argc == 2 && strcmp(argv[1], "--bundle-info") == 0) {
        printf("{\"version\":\"%s\",\"platform\":\"%s\",\"compressed_bytes\":%" PRIu64 ",\"cached\":%s,\"cache_dir\":", SAST_VERSION, SAST_ARCH, payload.root_size, exists(ready) ? "true" : "false");
        json_string(cache);
        printf(",\"payload_sha256\":\"%s\"}\n", hash);
        return 0;
    }
    make_dirs(base);
    format_path(lock_path, "%s/.install.lock", base);
    int lock = open(lock_path, O_CREAT | O_RDWR | O_CLOEXEC | O_NOFOLLOW, 0600);
    if (lock < 0 || flock(lock, LOCK_EX)) fail("Cannot lock runtime cache: %s", strerror(errno));
    if (!exists(ready)) {
        char stage[PATH_MAX], busy[PATH_MAX], root[PATH_MAX], marker[PATH_MAX];
        format_path(stage, "%s/.unpack-XXXXXX", base);
        if (!mkdtemp(stage)) fail("Cannot create extraction directory: %s", strerror(errno));
        format_path(busy, "%s/busybox", stage);
        format_path(root, "%s/rootfs", stage);
        int output = open(busy, O_CREAT | O_EXCL | O_WRONLY, 0700);
        if (output < 0) fail("Cannot prepare extractor: %s", strerror(errno));
        copy_range(self, output, payload.busy_offset, payload.busy_size);
        if (close(output)) fail("Cannot save extractor: %s", strerror(errno));
        if (mkdir(root, 0700)) fail("Cannot create runtime directory");
        fprintf(stderr, "Preparing bundled Python + Cppcheck + Clang/GCC (once, %.0f MB compressed)...\n", (double)payload.root_size / 1048576);
        int pipe_fd[2];
        if (pipe2(pipe_fd, O_CLOEXEC)) fail("Cannot open extraction pipe");
        pid_t child = fork();
        if (child < 0) fail("Cannot start extractor: %s", strerror(errno));
        if (child == 0) {
            close(pipe_fd[1]);
            if (dup2(pipe_fd[0], STDIN_FILENO) < 0) _exit(2);
            execl(busy, "busybox", "tar", "-xzf", "-", "-C", root, (char *)NULL);
            _exit(2);
        }
        close(pipe_fd[0]);
        void (*previous_pipe)(int) = signal(SIGPIPE, SIG_IGN);
        copy_range(self, pipe_fd[1], payload.root_offset, payload.root_size);
        close(pipe_fd[1]);
        signal(SIGPIPE, previous_pipe);
        if (wait_child(child)) fail("Extraction failed; incomplete files are in %s", stage);
        format_path(marker, "%s/.ready", stage);
        int marker_fd = open(marker, O_CREAT | O_EXCL | O_WRONLY, 0600);
        if (marker_fd < 0) fail("Cannot finalize runtime cache");
        close(marker_fd);
        if (rename(stage, cache)) fail("Cannot activate runtime cache: %s", strerror(errno));
    }
    flock(lock, LOCK_UN);
    close(lock);
    close(self);

    char root[PATH_MAX], loader[PATH_MAX], libraries[PATH_MAX], proot[PATH_MAX], cwd[PATH_MAX];
    format_path(root, "%s/rootfs", cache);
    const char *multiarch = "x86_64-linux-gnu", *ld_name = "ld-linux-x86-64.so.2";
    format_path(libraries, "%s/usr/lib/%s", root, multiarch);
    format_path(loader, "%s/%s", libraries, ld_name);
    format_path(proot, "%s/usr/bin/proot", root);
    if (!exists(loader) || !exists(proot)) fail("Cached toolchain is incomplete: %s", cache);
    if (!getcwd(cwd, sizeof cwd)) fail("Cannot determine current directory");

    /* Guest tools use the bundled userspace; project paths keep their host names. */
    unsetenv("LD_LIBRARY_PATH");
    unsetenv("LD_PRELOAD");
    unsetenv("PYTHONHOME");
    unsetenv("PYTHONPATH");
    setenv("PATH", "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin", 1);
    setenv("PYTHONPATH", "/opt/sast", 1);
    setenv("PYTHONDONTWRITEBYTECODE", "1", 1);
    setenv("SAST_PORTABLE", "1", 1);
    setenv("SAST_TARGET", SAST_ARCH, 1);
    setenv("SAST_ASSETS_DIR", "/opt/sast/examples", 1);
    setenv("SAST_BUNDLE_CACHE", cache, 1);
    setenv("PROOT_NO_SECCOMP", "1", 1);
    char executable[PATH_MAX];
    ssize_t executable_size = readlink("/proc/self/exe", executable, sizeof executable - 1);
    if (executable_size > 0) { executable[executable_size] = '\0'; setenv("SAST_BINARY", executable, 1); }

    char **command = calloc((size_t)argc + 64, sizeof *command);
    if (!command) fail("Out of memory");
    int n = 0;
#define ARG(value) command[n++] = (char *)(value)
    ARG(loader); ARG("--library-path"); ARG(libraries); ARG(proot);
    ARG("-r"); ARG(root);
    const char *binds[] = {"/dev", "/proc", "/sys", "/tmp", "/home", "/mnt", "/media", "/run/user", "/etc/resolv.conf", "/etc/hosts", NULL};
    for (int i = 0; binds[i]; ++i) if (exists(binds[i])) { ARG("-b"); ARG(binds[i]); }
    /* /host makes uncommon locations accessible without hiding bundled /usr. */
    ARG("-b"); ARG("/:/host");
    char cwd_bind[PATH_MAX], guest_cwd[PATH_MAX];
    bool system_cwd = strcmp(cwd, "/") == 0;
    const char *reserved[] = {"/usr", "/bin", "/sbin", "/lib", "/lib64", "/etc", "/opt", NULL};
    for (int i = 0; reserved[i]; ++i) {
        size_t size = strlen(reserved[i]);
        if (strncmp(cwd, reserved[i], size) == 0 && (cwd[size] == '/' || cwd[size] == '\0')) system_cwd = true;
    }
    if (system_cwd) format_path(guest_cwd, "/host%s", cwd);
    else {
        format_path(cwd_bind, "%s:%s", cwd, cwd);
        ARG("-b"); ARG(cwd_bind);
        format_path(guest_cwd, "%s", cwd);
    }
    ARG("-w"); ARG(guest_cwd);
    ARG("/usr/bin/python3"); ARG("/opt/sast/portable_entry.py");
    for (int i = 1; i < argc; ++i) ARG(argv[i]);
    command[n] = NULL;
    execv(loader, command);
    fail("Cannot start bundled runtime: %s", strerror(errno));
}
