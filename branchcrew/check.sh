# Invoked by the runner in a fresh container. Only /work is used for the build.
set -eu
umask 077
ulimit -f 1024
tar --no-same-owner -xf -
mkdir classes
if ! timeout -k 2 30 javac --release 17 -proc:none -encoding UTF-8 -d classes ./*.java >build.log 2>&1
then
    head -c 8192 build.log >&2
    exit 20
fi
if timeout -k 2 15 java -ea -cp classes "$1" >test.log 2>&1
then
    exit 0
else
    status=$?
    head -c 8192 test.log >&2
    if [ "$status" -eq 1 ] && grep -q 'java.lang.AssertionError' test.log
    then
        exit 21
    fi
    exit 22
fi
