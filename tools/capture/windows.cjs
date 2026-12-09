// Marketing captures of the Windows app (AL1-SPEC-0014 §9): the real app in a throwaway --home folder per theme, the
// shared synthetic dataset imported with --import-todo (the app's own Tasks → Import validation), the default
// mountain background, then the app's --snapshot of My Day and of the Summer vacation list.
//
//   node tools/capture/windows.cjs <HeyGenda.exe> <outdir>
//
// Writes windows-myday-<theme>.png and windows-lists-<theme>.png: 1024×640 logical px at 200 % (2048×1280).
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const crypto = require("node:crypto");
const { execFileSync } = require("node:child_process");

const [exe, outdir] = process.argv.slice(2);
const dataset = JSON.parse(fs.readFileSync(path.join(__dirname, "../../config/screenshot-dataset.json"), "utf8"));
const today = new Date();
const day = (n) => new Date(today.getFullYear(), today.getMonth(), today.getDate() + n).toLocaleDateString("en-CA");
const id = () => crypto.randomUUID().replace(/-/g, "");

function todoDocument() {
  const start = Date.now() - 3600_000;
  let n = 0;
  const stamp = () => new Date(start + 1000 * ++n).toISOString();
  const lists = [], tasks = [];
  const toTask = (t, listId, myDay, position) => {
    const created = stamp();
    return {
      id: id(), listId, title: t.title, notes: "", completed: !!t.done, important: !!t.important, position,
      createdUtc: created, modifiedUtc: created, completedUtc: t.done ? created : undefined,
      // A repeating task without a date is due today, as the app makes it when Repeat is chosen.
      dueDate: t.due !== undefined ? day(t.due) : t.repeat ? day(0) : undefined, myDayDate: myDay ? day(0) : undefined,
      recurrence: t.repeat === "weekly" ? { frequency: "Weekly", interval: 1, daysOfWeek: [] } : undefined,
      subtasks: (t.steps || []).map((s) => ({ id: id(), title: s, completed: false })),
      reminders: [], attachments: [],
    };
  };
  dataset.lists.forEach((l, i) => {
    const list = { id: id(), name: l.name, position: i, createdUtc: stamp() };
    lists.push(list);
    l.tasks.forEach((t, j) => tasks.push(toTask(t, list.id, false, j)));
  });
  dataset.myDay.forEach((t, j) => {
    const list = t.list ? lists.find((l) => l.name === t.list).id : ""; // "" = the default list
    tasks.push(toTask(t, list, true, 100 + j));
  });
  return { format: "alondra1-todo", version: 1, exportedUtc: new Date().toISOString(), groups: [], lists, tasks, history: [] };
}

fs.mkdirSync(outdir, { recursive: true });
const doc = path.join(os.tmpdir(), `heygenda-capture-${process.pid}.json`);
fs.writeFileSync(doc, JSON.stringify(todoDocument(), null, 2));
for (const theme of ["light", "dark"]) {
  for (const [screen, select] of [["myday", "myday"], ["lists", "list-name:Summer vacation"]]) {
    const home = fs.mkdtempSync(path.join(os.tmpdir(), "heygenda-capture-"));
    const png = path.join(path.resolve(outdir), `windows-${screen}-${theme}.png`);
    const args = [`--home=${home}`, `--import-todo=${doc}`, `--theme=${theme}`, "--width=1024", "--height=640", "--scale=2",
      "--open=To-do", `--select=${select}`, `--snapshot=${png}`, "--exit"];
    execFileSync(exe, args, { stdio: "inherit", timeout: 120_000 });
    if (!fs.existsSync(png)) throw new Error(`no snapshot for ${screen} ${theme}; see ${home}\\logs`);
    console.log(`windows-${screen}-${theme}.png`);
    fs.rmSync(home, { recursive: true, force: true });
  }
}
fs.rmSync(doc, { force: true });
