"""Interactive development sandbox, isolated from the frozen JSONL reader."""
import itertools
import sys
import tkinter as tk
from tkinter import ttk

from proof_inspector import NAVY, TEXT, MUTED, TEAL, AMBER, RED, BG, WHITE, lab, btn, card
import reformulate as m

EXAMPLES = [
    ("01    Condition nécessaire", "Only calm pilots are eligible.",
     "If someone is eligible, then they are calm and a pilot.", "Only careful drivers are approved."),
    ("02    Portée de la négation", "Mira is eligible only if she is calm.",
     "If Mira is eligible, then Mira is calm.", "Ada is active only if she is not quiet."),
    ("03    Deux sens différents", "Being trained is necessary for being eligible.",
     "If someone is eligible, then they are trained.", "Being calm is sufficient for being ready."),
    ("04    Enseigner une tournure", "Being awake is mandatory for being alert.",
     "If someone is alert, then they are awake.", "Being ready is mandatory for being safe."),
    ("05    Lecture directe", "Only calm pilots are eligible.",
     "If someone is eligible, then they are calm and a pilot.", "Every careful driver is approved."),
]


def show(r):
    if not r:
        return "Abstention"
    name = "Tout individu" if r["subject"] == "*" else r["subject"].capitalize()
    return name + "    ·    " + " et ".join(r["if"]) + "  →  " + " et ".join(r["then"])


def witness(a, b):
    if not a or not b or a["subject"] != b["subject"]:
        return None
    names = sorted({m.atom(v) for r in (a, b) for v in r["if"] + r["then"]})
    for vals in itertools.product((False, True), repeat=len(names)):
        world = dict(zip(names, vals))
        if m.truth(a, world) != m.truth(b, world):
            return world
    return None


class Demo:
    def __init__(self, root):
        root.title("GrandNexus   •   Apprendre par reformulation")
        root.geometry("1140x760")
        root.minsize(1000, 715)
        root.config(bg=BG)
        bar = tk.Frame(root, bg=NAVY, padx=22, pady=14)
        bar.pack(fill="x")
        lab(bar, "GrandNexus   /   Apprendre par reformulation", 16, True, WHITE).pack(side="left")
        lab(bar, "LABORATOIRE    •    HORS LIGNE", 10, True, "#9cdcca").pack(side="right")
        row = tk.Frame(root, bg=BG)
        row.pack(fill="x", padx=22, pady=12)
        self.example = ttk.Combobox(row, state="readonly", values=[x[0] for x in EXAMPLES],
                                    width=32, font=("Segoe UI", 11))
        self.example.pack(side="left", ipady=3)
        self.example.current(0)
        self.example.bind("<<ComboboxSelected>>", self.load)
        btn(row, "Réinitialiser", self.load).pack(side="left", padx=8)
        btn(row, "Charger les 30 leçons A", self.load_a).pack(side="right")
        btn(row, "Effacer la mémoire", self.reset).pack(side="right", padx=8)
        lab(root, "Anglais contrôlé   ·   Une implication par phrase   ·   A → B signifie « si A, alors B ».   "
            "Les essais restent dans cette fenêtre. Aucun accès au lot privé.", 10, fg=MUTED).pack(
                side="bottom", padx=22, pady=12, fill="x")
        body = tk.Frame(root, bg=BG)
        body.pack(fill="both", expand=True, padx=22)
        left, right = card(body), card(body)
        left.place(x=0, y=0, relwidth=.45, relheight=1)
        right.place(relx=.465, y=0, relwidth=.535, relheight=1)
        lab(left, "01    ENSEIGNER UNE RÈGLE LOCALE", 10, True, TEAL).pack(fill="x")
        self.edits = []
        for label in ("Phrase d’origine", "Reformulation que tu confirmes", "Nouvelle phrase"):
            if len(self.edits) == 2:
                btn(left, "Apprendre cette leçon seule", self.learn, True).pack(fill="x", pady=(9, 8))
                self.memory = lab(left, "", 10, True, TEAL, wraplength=390)
                self.memory.pack(fill="x", pady=(1, 13))
                lab(left, "02    ESSAYER LE TRANSFERT", 10, True, TEAL).pack(fill="x")
            lab(left, label, 10, True).pack(fill="x", pady=(9, 4))
            entry = tk.Text(left, font=("Segoe UI", 11), height=2, width=1, wrap="word",
                            bg="#f1f6f5", fg=TEXT, bd=0, padx=10, pady=9, undo=True)
            entry.pack(fill="both", expand=True)
            self.edits.append(entry)
            entry.bind("<<Modified>>", self.changed)
        btn(left, "Comparer les trois lectures", self.compare, True).pack(fill="x", pady=(12, 0))
        lab(right, "03    COMPARAISON", 10, True, TEAL).pack(fill="x")
        self.title = lab(right, "", 16, True)
        self.title.pack(fill="x", pady=(7, 5))
        self.out = tk.Text(right, wrap="word", bd=0, highlightthickness=0, bg=WHITE, fg=TEXT,
                           font=("Segoe UI", 11), width=1, spacing3=3, height=4)
        self.out.tag_configure("section", foreground=TEAL, font=("Segoe UI", 11, "bold"), spacing1=9)
        self.out.tag_configure("answer", foreground=NAVY, font=("Segoe UI", 12, "bold"))
        self.out.tag_configure("muted", foreground=MUTED, font=("Segoe UI", 10))
        sb = ttk.Scrollbar(right, command=self.out.yview)
        sb.pack(side="right", fill="y")
        self.out.configure(yscrollcommand=sb.set)
        self.out.pack(fill="both", expand=True)
        self.snapshot = None
        self.load()

    def inputs(self):
        return tuple(w.get("1.0", "end-1c").strip() for w in self.edits)

    def clear(self, title, color=TEXT):
        self.title.configure(text=title, fg=color)
        self.out.configure(state="normal")
        self.out.delete("1.0", "end")
        self.out.configure(state="disabled")

    def changed(self, event):
        if not event.widget.edit_modified():
            return
        event.widget.edit_modified(False)
        values = self.inputs()
        if self.snapshot != values:
            if self.mode == "single" and values[:2] != self.lesson:
                self.banks = m.memories([])
                self.mode = "empty"
                self.memory.configure(text="Leçon modifiée. Apprends-la à nouveau.", fg=AMBER)
            self.snapshot = None
            self.clear("Nouvelle comparaison à lancer", AMBER)

    def load(self, *_):
        for widget, value in zip(self.edits, EXAMPLES[self.example.current()][1:]):
            widget.delete("1.0", "end")
            widget.insert("1.0", value)
            widget.edit_reset()
        self.learn()

    def reset(self):
        self.mode = "empty"
        self.banks = m.memories([])
        self.memory.configure(text="Mémoire vide. La grammaire de base reste active.", fg=MUTED)
        self.compare()

    def load_a(self):
        self.mode = "public"
        self.banks = m.memories(m.load_a())
        self.memory.configure(text="Lot A chargé. La leçon saisie est écartée.", fg=TEAL)
        self.compare()

    def learn(self):
        source, confirmation, _ = self.inputs()
        self.lesson = source, confirmation
        try:
            self.banks = m.memories([dict(id="D1", source=source, confirmed=confirmation)])
        except ValueError as exc:
            self.reset()
            self.memory.configure(text=f"Leçon refusée ({exc}). Mémoire vide.", fg=RED)
            return
        self.mode = "single"
        self.memory.configure(text="D1    ·    Règle conforme à la reformulation saisie.", fg=TEAL)
        self.compare()

    def compare(self):
        self.snapshot = self.inputs()
        source = self.snapshot[2]
        r = m.predict(source, self.banks)
        _, entry = m.read(source, self.banks["validated"])
        self.clear("La lecture change" if r["raw"] != r["validated"] else
                   "Lecture directe" if r["none"] else
                   "Les deux mémoires concordent" if r["validated"] else "Lecture indéterminée")
        self.out.configure(state="normal")

        def put(value, tag=""):
            self.out.insert("end", value + "\n", tag)

        for mode, heading in zip(m.MODES, ("Sans mémoire", "Mémoire des premières lectures",
                                           "Mémoire des règles validées")):
            put(heading, "section")
            put(show(r[mode]), "answer")
        if entry and r["validated"]:
            f = m.frame(source)
            put("Provenance de la règle", "section")
            put("« " + f.cue + " »    ·    " + ", ".join(entry.origins) + "    ·    " +
                ("sens inversé" if entry.op.reverse else "sens direct"))
            if self.mode == "public":
                for sample in m.load_a():
                    if sample["id"] in entry.origins:
                        put(sample["id"] + "   " + sample["source"] + "   →   " + sample["confirmed"], "muted")
        world = witness(r["raw"], r["validated"])
        if world:
            put("Un cas qui distingue les deux lectures", "section")
            put("    ·    ".join(f"{k} = {'vrai' if v else 'faux'}" for k, v in world.items()))
            a, b = [m.truth(r[k], world) for k in ("raw", "validated")]
            put("Première lecture " + ("vraie" if a else "fausse") +
                "    ·    Règle validée " + ("vraie" if b else "fausse"))
        elif not r["validated"]:
            put("Aucune règle utilisable pour cette phrase. Vérifie la tournure, la portée et le sujet.")
        put("Limite du contrôle", "section")
        put("L’auditeur vérifie la logique de la reformulation confirmée. Une mauvaise "
            "reformulation peut enseigner une mauvaise règle.", "muted")
        self.out.configure(state="disabled")


def smoke(root, demo):
    root.update()
    assert demo.banks["validated"] and "careful" in demo.out.get("1.0", "end")
    demo.reset()
    assert not demo.banks["validated"]
    for i in range(len(EXAMPLES)):
        demo.example.current(i)
        demo.load()
        root.update()
        assert demo.mode == "single"
        demo.load_a()
        root.update()
        assert len(demo.banks["validated"]) == 29
    demo.load()
    demo.edits[1].insert("end", " ?")
    root.update()
    assert demo.mode == "empty"
    demo.learn()
    assert demo.mode == "empty"
    root.destroy()


if __name__ == "__main__":
    window = tk.Tk()
    if "--smoke" in sys.argv:
        window.withdraw()
    ui = Demo(window)
    if "--smoke" in sys.argv:
        smoke(window, ui)
    else:
        window.mainloop()
