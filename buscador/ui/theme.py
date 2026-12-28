"""Colores y estilos comunes a todas las pantallas."""
from tkinter import ttk

STRIPE_COLOR = "#F3F6FA"
ERROR_COLOR = "#FDEBEC"

UI = {
    "background": "#F4F7FB", "surface": "#FFFFFF", "ink": "#17253C",
    "muted": "#52647C", "border": "#D9E2ED", "primary": "#1557A0",
    "primary_hover": "#0D467F", "success": "#176647", "warning": "#9A5B0C",
    "danger": "#A6353E", "selected": "#DCEBFA",
}


def configure_ui(root):
    """Una sola configuración visual para todas las vistas ttk."""
    style = ttk.Style(root)
    if "clam" in style.theme_names():
        style.theme_use("clam")
    root.configure(background=UI["background"])
    style.configure(".", font=("Segoe UI", 10), background=UI["background"], foreground=UI["ink"])
    style.configure("TFrame", background=UI["background"])
    style.configure("Card.TFrame", background=UI["surface"], borderwidth=1, relief="solid")
    style.configure("TLabel", background=UI["background"], foreground=UI["ink"])
    for name, color in (("Title", UI["ink"]), ("Section", UI["ink"]),
                        ("Muted", UI["muted"]), ("Success", UI["success"]),
                        ("Warning", UI["warning"]), ("Danger", UI["danger"])):
        size = 19 if name == "Title" else 12 if name == "Section" else 10
        weight = "bold" if name in {"Title", "Section"} else "normal"
        style.configure(f"{name}.TLabel", font=("Segoe UI", size, weight), foreground=color)
        style.configure(f"Card.{name}.TLabel", background=UI["surface"], foreground=color)
    style.configure("Card.TLabel", background=UI["surface"])
    style.configure("TButton", padding=(12, 7), background=UI["surface"],
                    foreground=UI["ink"], bordercolor=UI["border"])
    style.map("TButton", background=[("active", "#E9F1FA"), ("disabled", "#EFF2F6")],
              foreground=[("disabled", "#8794A4")])
    style.configure("Primary.TButton", background=UI["primary"], foreground="#FFFFFF",
                    bordercolor=UI["primary"], padding=(14, 8))
    style.map("Primary.TButton", background=[("active", UI["primary_hover"]),
                                              ("disabled", "#AAB9CA")],
              foreground=[("disabled", "#F7F9FC")])
    style.configure("TEntry", fieldbackground=UI["surface"], padding=5)
    style.configure("TCombobox", fieldbackground=UI["surface"], padding=5)
    style.configure("TLabelframe", background=UI["background"], bordercolor=UI["border"], padding=10)
    style.configure("TLabelframe.Label", background=UI["background"],
                    foreground=UI["ink"], font=("Segoe UI", 10, "bold"))
    style.configure("Treeview", background=UI["surface"], fieldbackground=UI["surface"],
                    foreground=UI["ink"], rowheight=29, bordercolor=UI["border"], font=("Segoe UI", 10))
    style.map("Treeview", background=[("selected", UI["selected"])],
              foreground=[("selected", UI["ink"])])
    style.configure("Treeview.Heading", background="#EAF0F7", foreground=UI["ink"],
                    padding=(6, 7), font=("Segoe UI", 10, "bold"))
    style.map("Treeview.Heading", background=[("active", "#DAE6F3")])
    style.configure("TProgressbar", background=UI["primary"], troughcolor="#E3EBF4")
    _configure_home_ui(style)


def _configure_home_ui(style):
    """Colores del menú principal, sin cambiar las otras pantallas."""
    background = "#F8F6FC"
    hero = "#241747"
    style.configure("Home.TFrame", background=background)
    style.configure("HomeHero.TFrame", background=background, borderwidth=0, relief="flat")
    style.configure("HomeHeroTitle.TLabel", background=background, foreground=UI["ink"],
                    font=("Segoe UI", 20, "bold"))
    style.configure("HomeHeroEyebrow.TLabel", background=background, foreground=UI["primary"],
                    font=("Segoe UI", 9, "bold"))
    style.configure("HomeHeroSubtitle.TLabel", background=background, foreground=UI["muted"])
    style.configure("HomeSection.TLabel", background=background, foreground=UI["ink"],
                    font=("Segoe UI", 11, "bold"))
    style.configure("HomeMuted.TLabel", background=background, foreground=UI["muted"])
    style.configure("HomeData.TFrame", background="#FFFFFF", borderwidth=1,
                    bordercolor="#E5DFF0", relief="solid")
    style.configure("HomeDataTitle.TLabel", background="#FFFFFF", foreground=UI["ink"],
                    font=("Segoe UI", 12, "bold"))
    style.configure("HomeData.TCheckbutton", background="#FFFFFF")
    style.configure("HomeSelection.TButton", background="#EEE6FA", foreground="#463276", bordercolor="#D9CAEF")
    style.map("HomeSelection.TButton", background=[("disabled", "#F3EFF8"), ("pressed", "#DCCCF4"),
                                                   ("active", "#E6DAF7")])
    for name, color in (("Success", UI["success"]), ("Warning", UI["warning"]),
                        ("Active", UI["primary"]), ("Danger", UI["danger"]),
                        ("Muted", UI["muted"])):
        style.configure(f"HomeData{name}.TLabel", background="#FFFFFF", foreground=color)
    tones = {
        "Blue": ("#E9F5FF", "#146FB6"),
        "Purple": ("#F0E9FF", "#6937D3"),
        "Coral": ("#FFF0EC", "#D45E48"),
        "Teal": ("#E6F8F3", "#0A9475"),
    }
    for tone, (tint, color) in tones.items():
        style.configure(f"Home{tone}.TFrame", background=tint)
        style.configure(f"Home{tone}.TButton", background=color, foreground="#FFFFFF",
                        bordercolor=color, padding=(14, 9), font=("Segoe UI", 11, "bold"))
        style.map(f"Home{tone}.TButton", background=[("active", hero), ("disabled", "#AFA7BD")],
                  foreground=[("disabled", "#E8E4EF")])


def style_text(widget):
    widget.configure(font=("Segoe UI", 10), background=UI["surface"],
                     foreground=UI["ink"], insertbackground=UI["ink"],
                     selectbackground=UI["selected"], relief="solid", borderwidth=1,
                     highlightthickness=1, highlightbackground=UI["border"],
                     highlightcolor=UI["primary"], padx=8, pady=6)
    return widget
