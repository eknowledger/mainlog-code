# toolbench: hello world

The smallest working tool from the toolbench post on [mainLog](https://mainlog.dev/posts/toolbench/), and a plain
HTML page that runs it. [toolbench](https://www.eknowledger.com/toolbench/) turns a function and a manifest into a
working tool in a web page: the runtime builds the form, runs the function and draws what it returns.

Node 22.18 or later (the tests run TypeScript directly). No build step for the tool itself.

```sh
npm install
npm test            # the fixture harness: manifest, fixtures and samples
npm run typecheck
npm run dev         # the page, at the address Vite prints
```

## The tool

`tools/hello/` is a complete tool directory:

| File | What it is |
|---|---|
| `index.ts` | The function. It returns a line of text, or an error naming the input at fault when the name is empty |
| `tool.json` | The manifest: one text input, the two kinds of result the function can return, and the contract version |
| `cases.json` | Inputs with the exact results they must produce |
| `README.md` | The help text a host can show beside the tool |

Nothing in it draws the form, the Run button or the result, and it imports only types from `@toolbench/sdk`.

## The page

`host/` is the part of toolbench a website writes once, here as a plain Vite page with no framework:

- `registry.ts`: two literal `import.meta.glob` calls, the manifests eager and the modules lazy, so each tool is a
  chunk of its own that the browser fetches when the tool opens.
- `main.ts`: `defineToolHost({ source })`, which defines the `<tool-host>` element.
- `index.html`: one `<tool-host tool="hello" mode="page">`.
- `vite.config.ts`: `toolbench()` from `@toolbench/runtime/vite`, which checks every `tool.json` during the build, so
  the page never downloads the manifest checker, and a bad manifest fails the build naming the file and the field.

A tool that runs in a worker also needs a worker entry the host owns, because only the host's bundler can see the
tool modules. The getting-started guide covers it: <https://www.eknowledger.com/toolbench/docs.html>.

## The test

`test/fixtures.test.ts` is the three-line call to `checkToolDirectory` from `@toolbench/sdk/fixtures`. It validates
the manifest, checks the directory name is the tool's id, runs every case in `cases.json` and compares the result
exactly, and runs every sample the manifest offers.

The packages are [`@toolbench/sdk`](https://www.npmjs.com/package/@toolbench/sdk) and
[`@toolbench/runtime`](https://www.npmjs.com/package/@toolbench/runtime), pinned here to 0.15.0, the version mainLog
runs.
