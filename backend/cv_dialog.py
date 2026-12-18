"""Review user-visible draft wording against the selected sources on Windows."""

import json
import sys
import tkinter as tk
from tkinter import ttk
from tkinter.scrolledtext import ScrolledText


def review(job_id, title, report, summary, lines):
    root = tk.Tk()
    root.title("Search Chamba · Revisar CV antes de guardar")
    root.geometry(f"{min(860, root.winfo_screenwidth() - 50)}x{min(700, root.winfo_screenheight() - 100)}")
    ttk.Label(root, text=f"#{job_id} · {title}", font=("Segoe UI", 12, "bold"), wraplength=720).pack(anchor="w", padx=15, pady=10)
    score = "Sin requisitos" if report["percent"] is None else f"Cobertura semántica: {report['percent']} %"
    ats = report.get("ats", {})
    keywords = ats.get("keywords", {})
    if keywords.get("percent") is not None:
        score += f"   |   Palabras clave: {keywords['found']}/{keywords['total']} ({keywords['percent']} %)"
    tm = (ats.get("title_match") or {}).get("percent")
    if tm is not None:
        score += f"   |   Titular: {tm} %"
    doc_state = "OK" if ats.get("document_pass", True) else "REVISAR"
    fill = ats.get("fill_ratio")
    fill_txt = f" ({int(round(fill * 100))} %)" if isinstance(fill, (int, float)) else ""
    ttk.Label(root, text=f"{report['engine']} · {report['model']}   |   {score}   |   1 página{fill_txt}   |   Lectura: {doc_state}").pack(
        anchor="w", padx=15
    )
    bar = ttk.Frame(root)
    bar.pack(side="bottom", fill="x", padx=14, pady=12)

    def accept():
        print("approved", flush=True)
        root.destroy()

    ttk.Button(bar, text="Guardar borrador", command=accept).pack(side="right")
    cancel = ttk.Button(bar, text="Cancelar", command=root.destroy)
    cancel.pack(side="right", padx=12)
    area = ScrolledText(root, wrap="word", font=("Segoe UI", 10), padx=14, pady=12)
    area.pack(fill="both", expand=True, padx=14, pady=10)
    area.tag_configure("title", font=("Segoe UI", 11, "bold"))
    area.tag_configure("source", foreground="#526070")
    area.insert("end", report["headline"] + "\n", "title")
    area.insert("end", summary + "\n\n" + ", ".join(report["skills"]) + "\n\n")
    for original, line in lines:
        area.insert("end", "• " + line + "\n")
        if line != original:
            area.insert("end", "Original · " + original + "\n", "source")
        area.insert("end", "\n")
    missing = keywords.get("missing") or []
    skills_only = keywords.get("skills_only") or []
    stuffing = ats.get("stuffing") or []
    if missing or skills_only or stuffing:
        notes = []
        if missing:
            notes.append("Ausentes: " + ", ".join(missing[:12]))
        if skills_only:
            notes.append("Solo en habilidades: " + ", ".join(skills_only[:12]))
        if stuffing:
            notes.append("Repetición alta: " + ", ".join(stuffing[:8]))
        area.insert("end", "\n".join(notes) + "\n\n", "source")
    area.insert("end", "Comprueba cifras, traducciones y responsabilidades. Guardar no envía una postulación.", "title")
    area.configure(state="disabled")
    root.bind("<Escape>", lambda event: root.destroy())
    root.after(300000, root.destroy)
    root.attributes("-topmost", True)
    root.after(1200, lambda: root.attributes("-topmost", False))
    cancel.focus_set()
    root.mainloop()


if __name__ == "__main__":
    review(*json.load(sys.stdin))
