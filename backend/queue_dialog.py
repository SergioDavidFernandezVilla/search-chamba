"""Standalone review window. stdout is reserved for explicit approval."""

import json
import sys
import tkinter as tk
from tkinter import ttk


def review(rows, engine, model, count):
    root = tk.Tk()
    root.title("Search Chamba · Revisar cambios locales")
    root.geometry(f"{min(1100, root.winfo_screenwidth() - 60)}x{min(680, root.winfo_screenheight() - 120)}")
    root.columnconfigure(0, weight=1)
    root.rowconfigure(2, weight=1)
    title = f"{count} evaluaciones · {len(rows) - count} descartes geográficos · {engine} / {model}"
    ttk.Label(root, text=title, font=("Segoe UI", 12, "bold")).grid(row=0, padx=14, pady=10, sticky="w")
    ttk.Label(
        root, text="Se archivarán los análisis anteriores. No se enviarán postulaciones. Selecciona una fila para ver el motivo."
    ).grid(row=1, padx=14, pady=6, sticky="w")
    table = ttk.Treeview(root, show="headings", columns=("ID", "Empresa", "Puesto", "Cambio", "Motivo"))
    for col, width in zip(table["columns"], (52, 130, 295, 135, 360)):
        table.heading(col, text=col)
        table.column(col, width=width, minwidth=44)
    for idx, entry in enumerate(rows):
        table.insert("", "end", iid=str(idx), values=entry)
    bar = ttk.Scrollbar(root, command=table.yview)
    table.configure(yscrollcommand=bar.set)
    table.grid(row=2, column=0, sticky="nsew", padx=(14, 0))
    bar.grid(row=2, column=1, sticky="ns")
    detail = ttk.Label(root, wraplength=740)
    detail.grid(row=3, sticky="w", padx=14, pady=8)

    def select(event):
        if table.selection():
            detail.configure(text=" · ".join(map(str, rows[int(table.selection()[0])])))

    table.bind("<<TreeviewSelect>>", select)
    actions = ttk.Frame(root)
    actions.grid(row=4, padx=14, pady=12, sticky="e")

    def accept():
        print("approved", flush=True)
        root.destroy()

    cancel = ttk.Button(actions, text="Cancelar", command=root.destroy)
    cancel.pack(side="left", padx=10)
    ttk.Button(actions, text=f"Autorizar {len(rows)} cambios", command=accept).pack(side="left")
    root.bind("<Escape>", lambda event: root.destroy())
    root.after(300000, root.destroy)
    root.attributes("-topmost", True)
    root.after(1200, lambda: root.attributes("-topmost", False))
    cancel.focus_set()
    root.mainloop()


if __name__ == "__main__":
    review(*json.load(sys.stdin))
