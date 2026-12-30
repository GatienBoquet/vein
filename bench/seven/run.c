// Runs a command and writes "wall_ms cpu_ms rss_mb status" to a file. Small, so that the peak memory
// a child inherits from its parent before exec does not hide its own.
#define _GNU_SOURCE
#include <errno.h>
#include <stdio.h>
#include <time.h>
#include <unistd.h>
#include <sys/wait.h>
#include <sys/resource.h>
int main(int c, char **v) {
  struct timespec a, b;
  struct rusage u;
  int s;
  if (c < 3) { fputs("usage: run-static OUTPUT PROGRAM [ARGS...]\n", stderr); return 2; }
  if (clock_gettime(CLOCK_MONOTONIC, &a)) { perror("clock_gettime"); return 1; }
  pid_t p = vfork();
  if (p < 0) { perror("vfork"); return 1; }
  if (!p) { execvp(v[2], v + 2); _exit(127); }
  while (wait4(p, &s, 0, &u) < 0) {
    if (errno == EINTR) continue;
    perror("wait4");
    return 1;
  }
  if (clock_gettime(CLOCK_MONOTONIC, &b)) { perror("clock_gettime"); return 1; }
  FILE *f = fopen(v[1], "w");
  if (!f) { perror(v[1]); return 1; }
  fprintf(f, "%f %f %f %d\n", (b.tv_sec-a.tv_sec)*1e3+(b.tv_nsec-a.tv_nsec)/1e6, (u.ru_utime.tv_sec+u.ru_stime.tv_sec)*1e3+(u.ru_utime.tv_usec+u.ru_stime.tv_usec)/1e3, u.ru_maxrss/1024.0, s);
  int failed = ferror(f);
  if (fclose(f) || failed) { perror(v[1]); return 1; }
  return 0;
}
