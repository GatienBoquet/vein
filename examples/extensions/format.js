// Formats a file with Prettier after each change to it, and tells the model when that fails.
vein.on("result", async ({ tool, args, text, error }) => {
  if (error || !["edit", "write"].includes(tool) || !/\.(js|ts|tsx|css|json|md)$/.test(args.path)) return;
  const path = `'${args.path.replaceAll("'", "'\\''")}'`;
  const run = await tools.bash({ command: `npx --no-install prettier --write ${path}`, timeout: 30 });
  return run.exit_code === 0 ? `${text}\nPrettier formatted it; read it again before the next edit.` : `${text}\nPrettier failed:\n${run.output}`;
});
