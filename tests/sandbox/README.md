# APT integration tests

The tests install and upgrade synthetic packages inside a dedicated Ubuntu image. The container uses local repositories with APT metadata from `scenarios/apply.toml`. Each scenario starts from its own installed package set, and the test image drops the Ubuntu repository indexes and definitions after installing the test dependencies.

From the repository root, build the image then start the tests in a disposable container.

```sh
docker build --tag uptriage-sandbox:local tests/sandbox
docker run --rm --network none \
  --env UPTRIAGE_TEST_SANDBOX=1 \
  --mount "type=bind,src=$PWD,dst=/src,readonly" \
  --tmpfs /work:exec,mode=755 \
  uptriage-sandbox:local /usr/bin/python3 -m pytest -p no:cacheprovider -m sandbox tests/integration
```

The test setup checks the flag, root access inside Docker, the dedicated image marker, and that only the loopback interface exists before it invokes APT or dpkg.
