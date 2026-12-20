"""GrandNexus one-question desktop reader. Offline, no external UI libraries."""
import re
import tkinter as tk
from tkinter import messagebox, ttk

from clarify_once import Clarification
from investigation_guard import Stop


PAPER, WHITE, INK, SOFT = "#f1f5f3", "#ffffff", "#132e3b", "#455f6b"
TEAL, LINE, GOLD = "#10675b", "#d4e2dc", "#ffe4a3"
STATES = {"yes": "Oui", "no": "Non", "contradictory": "Contradiction",
          "unknown": "Indéterminé", "review": "À vérifier", None: "En attente"}
CASES = (
    ("01   La sélection", "The box is blue. If the token is round and striped, it is selected.",
     "round = rond\nselected = retenu", "rond", "retenu", "rond, !raye", "raye"),
    ("02   La cloche", "The bell rings when the door is shut and locked.",
     "shut = fermee\nrings = sonne", "fermee", "sonne", "fermee, verrouillee", "verrouillee"),
    ("03   Le prisme", "If the prism is clear and lit, it glows.",
     "clear = clair\nglows = brille", "clair", "brille", "clair, !brille", "eclaire"),
    ("04   Sans question", "If the tile is marked and polished, it is chosen.",
     "marked = marque\nchosen = choisi", "marque", "choisi", "marque, choisi", "poli"),
)
NOTES = {
    "independent": "Le verdict tient même si on désactive la règle. Aucune précision utile.",
    "aligned": "Les conditions repérées correspondent à la règle proposée.",
    "context": "Tu as classé cet extrait comme contexte. La règle reste inchangée.",
    "uncertain": "La réponse est incertaine. Le verdict initial reste à vérifier.",
    "invalid": "Cette réponse ne permet pas de compléter la règle. Vérification nécessaire.",
}
REVIEW = "Impossible de rattacher une seule condition avec certitude. Vérification nécessaire."


def fmt(signs):
    return "  et  ".join("non " + s[1:] if s.startswith("!") else s for s in signs) or "—"


def parse_fields(values):
    text, lexicon, body, head, facts, suggestion = [v.strip() for v in values]
    symbols = lambda s: [v.strip() for v in s.split(",") if v.strip()]
    lex = {}
    for line in lexicon.splitlines():
        if line.strip():
            key, sign = [part.strip() for part in line.split("=")]
            if not key or key in lex:
                raise ValueError
            lex[key] = sign
    if len(text) > 400 or not text or len(lex) > 30 or len(symbols(facts)) > 40:
        raise ValueError
    return dict(source=text, quote=text, lex=lex, head=head,
                body=symbols(body), facts=symbols(facts)), suggestion


def explain(state):
    if state.reason != "added":
        return NOTES.get(state.reason, REVIEW)
    term = state.updated_body[-1]
    opposite = term[1:] if term.startswith("!") else "!" + term
    if term in state.facts:
        note = "La condition ajoutée est déjà confirmée."
    elif opposite in state.facts:
        note = "Un fait contredit la condition ajoutée."
    else:
        note = "Aucun fait ne confirme la condition ajoutée."
    return note + " " + {
        "unknown": "La règle ne suffit plus pour conclure. Cela ne prouve pas l’inverse.",
        "yes": "La conclusion reste justifiée.",
        "no": "La règle ne se déclenche plus et le fait négatif reste valable.",
        "contradictory": "Les éléments disponibles se contredisent encore.",
    }.get(state.after, REVIEW)


def label(parent, text, size=11, bold=False, color=INK, **options):
    return tk.Label(parent, text=text, fg=color, bg=parent["bg"], anchor="w", justify="left",
                    font=("Segoe UI", size, "bold" if bold else "normal"), **options)


def button(parent, text, command, primary=False):
    return tk.Button(parent, text=text, command=command, font=("Segoe UI", 10, "bold"),
                     bg=TEAL if primary else "#e5efeb", fg=WHITE if primary else INK,
                     relief="flat", padx=13, pady=8, borderwidth=0, cursor="hand2",
                     activebackground="#c4dbd4", activeforeground=INK)


def panel(parent):
    return tk.Frame(parent, bg=WHITE, padx=20, pady=17, highlightthickness=1,
                    highlightbackground=LINE)


class App:
    def __init__(self, root):
        self.root = root
        root.title("GrandNexus   •   Une question")
        root.configure(bg=PAPER)
        root.geometry("1000x660")
        root.minsize(975, 645)
        banner = tk.Frame(root, bg=INK, padx=24, pady=14)
        banner.pack(fill="x")
        label(banner, "GrandNexus    /    Une question", 16, True, WHITE).pack(side="left")
        label(banner, "HORS LIGNE    •    05", 10, True, "#9edccb").pack(side="right")
        bar = tk.Frame(root, bg=PAPER)
        bar.pack(fill="x", padx=24, pady=14)
        self.choice = ttk.Combobox(bar, state="readonly", width=28, font=("Segoe UI", 11),
                                   values=[c[0] for c in CASES])
        self.choice.pack(side="left", ipady=4)
        self.choice.current(0)
        self.choice.bind("<<ComboboxSelected>>", self.load)
        button(bar, "Modifier le dossier", self.edit).pack(side="left", padx=12)
        button(bar, "Recommencer", self.reset).pack(side="right")
        footer = tk.Frame(root, bg=PAPER)
        footer.pack(side="bottom", fill="x", padx=24, pady=13)
        label(footer, "Anglais contrôlé   ·   Une règle fournie   ·   ! indique une négation explicite", 10,
              color=SOFT).pack(side="left")
        self.count = label(footer, "", 10, True, TEAL)
        self.count.pack(side="right")
        self.area = tk.Frame(root, bg=PAPER)
        self.area.pack(fill="both", expand=True, padx=24)
        self.load()

    def load(self, event=None):
        self.values = CASES[self.choice.current()][1:]
        self.reset()

    def reset(self):
        item, self.suggestion = parse_fields(self.values)
        self.state = Clarification(item)
        self.draw()

    def draw(self):
        for widget in self.area.winfo_children():
            widget.destroy()
        s = self.state
        left = panel(self.area)
        left.place(x=0, y=0, relwidth=.49, relheight=1)
        right = panel(self.area)
        right.place(relx=.505, y=0, relwidth=.495, relheight=1)
        label(left, "01    TEXTE SOURCE", 10, True, TEAL).pack(fill="x")
        source = tk.Text(left, font=("Segoe UI", 14), height=5, wrap="word", bg=WHITE,
                         fg=INK, bd=0, highlightthickness=0, spacing2=4, width=1)
        source.insert("1.0", s.rule.source)
        if s.span:
            source.tag_add("focus", f"1.0+{s.span.start}c", f"1.0+{s.span.end}c")
            source.tag_config("focus", background=GOLD)
            source.see(f"1.0+{s.span.start}c")
        source.configure(state="disabled")
        source.pack(fill="x", pady=(10, 4))
        for title, value in [("Règle reçue", fmt(s.rule.body) + "  →  " + s.rule.head),
                             ("Faits connus", fmt(s.facts))]:
            label(left, title, 10, True, SOFT).pack(fill="x", pady=(12, 2))
            label(left, value, 12, wraplength=390).pack(fill="x")
        tk.Frame(left, bg=LINE, height=1).pack(fill="x", pady=19)
        label(left, "Verdict initial", 10, True, SOFT).pack(fill="x")
        label(left, STATES[s.before], 19, True).pack(fill="x")
        self.count.configure(text=f"{int(s.span is not None)} / 1 question")
        if s.after is None:
            label(right, "02    CLARIFICATION", 10, True, TEAL).pack(fill="x")
            phrase = s.span.extract(s.rule.source)
            label(right, f"« {phrase} » ajoute-t-il une condition pour « {s.rule.head} » ?",
                  15, True, wraplength=393).pack(fill="x", pady=(12, 14))
            label(right, "Précise le sens de l’extrait. Le moteur vérifiera ensuite les faits disponibles.",
                  11, color=SOFT, wraplength=390).pack(fill="x")
            label(right, "Symbole de la condition", 10, True).pack(fill="x", pady=(19, 5))
            self.answer_box = tk.Entry(right, font=("Consolas", 13), relief="solid", bd=1)
            self.answer_box.insert(0, self.suggestion)
            self.answer_box.pack(fill="x", ipady=7)
            self.answer_box.bind("<Return>", lambda e: self.submit())
            button(right, "Ajouter la condition et recalculer", self.submit, True).pack(fill="x", pady=(10, 6))
            button(right, "C’est du contexte", lambda: self.reply("context")).pack(fill="x", pady=3)
            button(right, "Je ne sais pas", lambda: self.reply("?")).pack(fill="x", pady=3)
        else:
            label(right, "02    DÉCISION", 10, True, TEAL).pack(fill="x")
            label(right, STATES[s.after], 21, True, TEAL if s.after != "review" else "#8a5300").pack(
                fill="x", pady=(12, 10))
            label(right, explain(s), 12, wraplength=390).pack(fill="x")
            label(right, "Règle après examen", 10, True, SOFT).pack(fill="x", pady=(22, 4))
            label(right, fmt(s.updated_body) + "  →  " + s.rule.head, 13, True,
                  wraplength=390).pack(fill="x")
            label(right, "Faits inchangés", 10, True, SOFT).pack(fill="x", pady=(18, 3))
            label(right, fmt(s.facts), 12, wraplength=390).pack(fill="x")
            button(right, "Essayer un autre dossier", self.next_case, True).pack(side="bottom", fill="x")

    def next_case(self):
        self.choice.current((max(0, self.choice.current()) + 1) % len(CASES))
        self.load()

    def submit(self):
        answer = self.answer_box.get().strip()
        if not re.fullmatch(r"!?[a-z][a-z0-9_]*", answer) or answer == "context":
            messagebox.showwarning("Symbole", "Utilise un nom en minuscules sans accent, par exemple raye ou !raye.")
            return
        self.reply(answer)

    def reply(self, answer):
        if self.state.after is None:
            self.state.answer(answer)
            self.draw()

    def edit(self):
        win = tk.Toplevel(self.root)
        win.title("Modifier le dossier")
        win.configure(bg=WHITE, padx=20, pady=14)
        win.transient(self.root)
        win.grab_set()
        fields = []
        titles = ["Texte en anglais contrôlé (If … and …, …)", "Lexique fourni, une association par ligne",
                  "Conditions déjà traduites, séparées par une virgule", "Conclusion proposée",
                  "Faits séparés par une virgule, ! pour nier", "Suggestion de symbole après la question (facultatif)"]
        for title, value, height in zip(titles, self.values, (3, 4, 1, 1, 1, 1)):
            label(win, title, 10, True).pack(fill="x")
            field = tk.Text(win, height=height, width=58, font=("Consolas", 11), wrap="word",
                            relief="solid", bd=1, padx=5, pady=4)
            field.insert("1.0", value)
            field.pack(fill="x", pady=(3, 8))
            fields.append(field)

        def apply():
            values = tuple(field.get("1.0", "end-1c") for field in fields)
            try:
                item, hint = parse_fields(values)
                state = Clarification(item)
            except (TypeError, ValueError, Stop):
                messagebox.showwarning("Dossier incomplet", "Vérifie le texte, les lignes terme = symbole et "
                                       "les noms logiques en minuscules sans accent.", parent=win)
                return
            self.values, self.suggestion, self.state = values, hint, state
            self.choice.set("Dossier personnalisé")
            win.destroy()
            self.draw()

        button(win, "Analyser ce dossier", apply, True).pack(fill="x", pady=(5, 0))


if __name__ == "__main__":
    window = tk.Tk()
    App(window)
    window.mainloop()
