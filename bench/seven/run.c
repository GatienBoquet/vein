// Runs a command and writes "wall_ms cpu_ms rss_mb status" to a file. Small, so that the peak memory
// a child inherits from its parent before exec does not hide its own.
#define _GNU_SOURCE
#include <stdio.h>
#include <time.h>
#include <unistd.h>
#include <sys/wait.h>
#include <sys/resource.h>
int main(int c, char **v) { struct timespec a, b; struct rusage u; int s;
  clock_gettime(CLOCK_MONOTONIC, &a); pid_t p = vfork(); if (!p) { execvp(v[2], v + 2); _exit(127); }
  wait4(p, &s, 0, &u); clock_gettime(CLOCK_MONOTONIC, &b); FILE *f = fopen(v[1], "w");
  fprintf(f, "%f %f %f %d\n", (b.tv_sec-a.tv_sec)*1e3+(b.tv_nsec-a.tv_nsec)/1e6, (u.ru_utime.tv_sec+u.ru_stime.tv_sec)*1e3+(u.ru_utime.tv_usec+u.ru_stime.tv_usec)/1e3, u.ru_maxrss/1024.0, s);
  return fclose(f); }
