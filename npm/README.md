# Vein

A fast coding agent for your terminal. You say what you want; it reads your code, changes it and runs the tests. It opens in a few milliseconds and works with your ChatGPT plan, an API key or a local model.

On Linux x86-64 (glibc 2.34 or newer), or in WSL on Windows:

```sh
npm install -g vein-agent
vein --login        # with your ChatGPT plan
cd my-project
vein --chatgpt
```

With an API key instead: `export OPENAI_API_KEY=your-key`, then `vein`.

The package holds the ready-made program, so Node plays no part once it is installed, and nothing runs at install time.

It is young, and it is not a sandbox: a command you allow can do anything you can. [Guide, manual, results and code](https://github.com/GatienBoquet/vein).
