# Working on Vein

Vein is a Blood package (`package.blood` and `.blood` files); the JavaScript engine for scripts is the package in `script/`. Run `blood guide` for the syntax and its laws, `blood guide std` for the signatures of the standard library, and `blood guide list` for all topics. After a fresh clone, run `blood pkg fetch` once.

## Before you open or change a pull request

Run this, and go on only when it ends with `Ready.`:

```sh
tools/ready.sh
```

It lints, runs every test, builds the program and tries it against a scripted model. **GitHub does not run the tests.** Its checks take less than a minute and only cover `tools/check.sh`, because everything is expected to have passed here first.

While you work, these are quicker:

```sh
tools/check.sh              # file sizes, types and linter: seconds
blood test -k "some words"  # tests by name
python3 e2e/run.py steer_enter 'mcp_*'    # the program, by name or pattern; build it first
```

## Rules

- **The linter has nothing to say, and it stays that way**, advice included. `tools/lint.py` fails for a single finding in our code. Fix the cause: no `blood-lint.json` that allows it, and no failure dropped only to keep it quiet. Where a failure truly does not matter, say why.
- **No file has more than 1000 lines.** Split it by what its parts are for, as `screen/` is. That goes for tests too.
- Fix what a check says. Don't silence it, don't leave it for later, and don't merge over a red one.
- A bug gets a test that fails without the fix.
- What a user can notice belongs in `docs/MANUAL.md`, in plain words.

## Errors and signatures

- A failure says what it is with a type, never with its text: `ChatError.kind` in `errors.blood`, `McpError.kind` in `mcp_config.blood`. "Nothing went wrong" is `.None`, not an empty string.
- Rights that go together have one name in `needs.blood`. Values that travel together get a struct.
