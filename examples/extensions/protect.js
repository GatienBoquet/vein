// Keeps the agent away from secrets, and stops commands you never want.
const closed = /(^|\/)(\.env(\..+)?|id_rsa|.*\.pem)$/;

vein.on("call", ({ tool, args }) => {
  if (args.path && closed.test(args.path)) return { block: `${args.path} is off limits.` };
  if (tool === "bash" && /\bgit\s+push\b.*--force/.test(args.command)) return { block: "No force pushes." };
});
