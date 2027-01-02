SHELL_FILES := install.sh $(wildcard container/*.sh scripts/*.sh) podman/podman tests/own_podman.sh
TESTS := $(wildcard tests/test_*.py)

.PHONY: check lint package $(TESTS)

# Faster with -j, since the parts don't depend on each other.
check: lint $(TESTS)

lint:
	shellcheck $(SHELL_FILES)
	for file in $(SHELL_FILES); do bash -n "$$file" || exit 1; done

$(TESTS):
	python3 -W error $@ --buffer

# Needs VERSION, NOTES, PODMAN_FILE, IMAGE and IMAGE_LAYERS; see scripts/package.sh.
package:
	scripts/package.sh . dist
