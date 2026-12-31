#include <stdio.h>
#include <string.h>

/* A bounded, line-oriented classifier with several observable branches. */
int main(int argc, char **argv) {
    if (argc != 2) return 2;
    FILE *f = fopen(argv[1], "rb");
    if (!f) return 2;
    char line[128];
    while (fgets(line, sizeof line, f)) {
        if (!strncmp(line, "name=", 5)) puts("label");
        else if (!strncmp(line, "limit=", 6)) puts("limit");
        else if (!strncmp(line, "mode=strict", 11)) puts("strict");
        else if (!strncmp(line, "enabled=true", 12)) puts("enabled");
        else puts("unknown");
    }
    return fclose(f) != 0;
}
