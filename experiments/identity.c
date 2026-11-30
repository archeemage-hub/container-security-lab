#include <stdio.h>
#include <unistd.h>

/* Diagnostic only: report container credentials; perform no privileged action. */
int main(void) {
    printf("{\"ruid\":%lu,\"euid\":%lu}\n",
           (unsigned long)getuid(), (unsigned long)geteuid());
    return 0;
}
