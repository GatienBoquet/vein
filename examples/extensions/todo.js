// A to-do list that you and the model share, kept between sessions.
//   /todo            shows it          /todo buy milk   adds to it          /todo done 2   ticks off
const list = () => load("list") ?? [];
const shown = () => list().map((t, i) => `${i + 1}. [${t.done ? "x" : " "}] ${t.text}`).join("\n") || "Nothing to do.";

function add(text) { store("list", [...list(), { text, done: false }]); }
function finish(n) {
  const all = list();
  if (!all[n - 1]) throw new Error(`There is no entry ${n}.`);
  all[n - 1].done = true;
  store("list", all);
}

vein.command({
  name: "todo",
  description: "show, add to or tick off the to-do list",
  run(text) {
    const done = /^done (\d+)$/.exec(text);
    if (done) finish(Number(done[1])); else if (text) add(text);
    return shown();
  },
});

vein.tool({
  name: "todo",
  description: "The user's to-do list. Without arguments it shows the list; `add` adds an entry, `done` ticks one off by its number.",
  parameters: { "add?": "Text of a new entry", "done?": { type: "number", description: "Number of a finished entry" } },
  run({ add: text, done }) {
    if (text) add(text);
    if (done) finish(done);
    return shown();
  },
});
