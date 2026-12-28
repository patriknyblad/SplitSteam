SHELL_FILES := install.sh container/entrypoint.sh $(wildcard scripts/*.sh)
TESTS := $(wildcard tests/test_*.py)

.PHONY: check lint package $(TESTS)

# Faster with -j, since the parts don't depend on each other.
check: lint $(TESTS)

lint:
	shellcheck $(SHELL_FILES)
	for file in $(SHELL_FILES); do bash -n "$$file" || exit 1; done

$(TESTS):
	python3 -W error $@ --buffer

# Needs IMAGE and IMAGE_LAYERS; see scripts/package.sh.
package:
	scripts/package.sh . dist
