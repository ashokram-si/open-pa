#!/bin/sh
# Run the Swift test suite.
#
# With full Xcode, plain `swift test` works. With Command Line Tools only,
# SwiftPM cannot locate swift-testing's Testing.framework for the test runner
# it synthesises, so plain `swift test` builds but runs zero tests. Passing the
# framework path to every target fixes that. Newer Command Line Tools (Swift
# 6.3) also keep the framework's lib_TestingInterop.dylib in a separate lib
# folder, which needs its own rpath. On the macOS 27 CLT the TestingMacros
# plugin lives in a plugins/testing/ subfolder the compiler does not search,
# so test sources fail with "plugin for module 'TestingMacros' not found"
# unless its folder is passed as a plugin path (#119). Extra arguments go to
# swift test (for example: scripts/test.sh --filter ParserTests).
set -eu
# Never the real io.github.ashokram-si.openpa Keychain items: a suite that forgets to set
# KeychainStore.service still reads and writes a throwaway one.
export OPENPA_KEYCHAIN_SERVICE="${OPENPA_KEYCHAIN_SERVICE:-io.github.ashokram-si.openpa.tests}"
cd "$(dirname "$0")/.."
# Nor the real settings, memory or status file (OPA-mac-11): the tests get a
# home folder of their own. Only the tests: the build keeps its caches.
HOME_FOR_TESTS="$(mktemp -d "${TMPDIR:-/tmp}/openpa-tests.XXXXXX")"
# macOS saves preferences for the real user whatever the home folder is. So the
# ones a test made go again: new since the start, and never the app's own,
# which has no name after "openpa".
PREFS="$HOME/Library/Preferences"
test_prefs() { ls "$PREFS" 2>/dev/null | grep -E '^(io\.github\.ashokram-si\.openpa|ai\.openpa|openpa\.tests?)\.[A-Za-z0-9.-]+\.plist$' || true; }
test_prefs > "$HOME_FOR_TESTS/before"
clean_up() {
  test_prefs | grep -vxFf "$HOME_FOR_TESTS/before" | while read -r f; do
    defaults delete "${f%.plist}" >/dev/null 2>&1 || true
    rm -f "$PREFS/$f"
  done
  rm -rf "$HOME_FOR_TESTS"
}
trap clean_up EXIT
mkdir -p "$HOME_FOR_TESTS/Library/Preferences"
CLT_FW=/Library/Developer/CommandLineTools/Library/Developer/Frameworks
CLT_LIB=/Library/Developer/CommandLineTools/Library/Developer/usr/lib
CLT_PLUGINS=/Library/Developer/CommandLineTools/usr/lib/swift/host/plugins/testing
if [ -d "$CLT_FW/Testing.framework" ] && ! xcrun --show-sdk-platform-path >/dev/null 2>&1; then
  PLUGINS=
  if [ -d "$CLT_PLUGINS" ]; then
    PLUGINS="-Xswiftc -plugin-path -Xswiftc $CLT_PLUGINS"
  fi
  swift build --build-tests \
    -Xswiftc -F -Xswiftc "$CLT_FW" \
    -Xlinker -rpath -Xlinker "$CLT_FW" \
    -Xlinker -rpath -Xlinker "$CLT_LIB" \
    $PLUGINS
  CFFIXED_USER_HOME="$HOME_FOR_TESTS" swift test --skip-build \
    -Xswiftc -F -Xswiftc "$CLT_FW" \
    -Xlinker -rpath -Xlinker "$CLT_FW" \
    -Xlinker -rpath -Xlinker "$CLT_LIB" \
    $PLUGINS \
    "$@"
  exit
fi
swift build --build-tests
CFFIXED_USER_HOME="$HOME_FOR_TESTS" swift test --skip-build "$@"
