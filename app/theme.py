"""Design tokens: the one place colour, spacing and type are decided, for both modes.

The page stylesheet, the hand-built charts and the Plotly template all read from here.
"""

import plotly.graph_objects as go

# The names and the order every page uses: code, short name, full name.
REGIONS = {
    "ERCO": ("Texas", "Texas (ERCOT)"),
    "CISO": ("California", "California (CAISO)"),
    "PJM": ("PJM", "PJM"),
    "MISO": ("Midcontinent", "Midcontinent (MISO)"),
    "NYIS": ("New York", "New York (NYISO)"),
}
SHORT = {code: names[0] for code, names in REGIONS.items()}
FULL = {code: names[1] for code, names in REGIONS.items()}

# Loads the two faces inside the hand-built frames. It must open the stylesheet, or the browser ignores it.
FONTS = ("@import url('https://fonts.googleapis.com/css2?family=Barlow:wght@400;500;600"
         "&family=Barlow+Semi+Condensed:wght@500;600;700&display=swap');")
FONT = "Barlow, Bahnschrift, system-ui, sans-serif"
FONT_HEAD = "'Barlow Semi Condensed', Bahnschrift, system-ui, sans-serif"

# 4 and 8 px spacing steps, corner radii and the type scale, the same in both modes.
SCALE = {
    "s1": "4px", "s2": "8px", "s3": "12px", "s4": "16px", "s5": "24px", "s6": "32px", "s7": "48px",
    "r1": "6px", "r2": "10px", "r3": "14px",
    "t1": "12px", "t2": "13px", "t3": "15px", "t4": "17px", "t5": "22px", "t6": "30px", "t7": "40px",
}

COLORS = {
    "light": {
        "page": "#f3f5f8", "surface": "#ffffff", "ink": "#101b34", "muted": "#56637f", "rule": "#d5dbe6",
        "axis": "#7d89a3", "accent": "#1b64be", "accent-soft": "#e4eefb", "hover": "#e8ecf3",
        "tip": "#ffffff",
        "header": "rgb(243 245 248 / 0.82)",
        "stage": "#101b34", "stage-ink": "#eef3ff", "stage-muted": "#9dabca", "stage-rule": "#263556",
        "stage-chip": "#1a2848",
        "model": "#338ced", "operator": "#f47a35", "sun": "#ffc247",
        "up": "#b42325", "down": "#1b64be", "up-stage": "#ff9a96", "down-stage": "#8cc2ff",
        "good": "#087a12", "bad": "#b42325", "warn": "#855000", "warn-soft": "#fdf0d2",
    },
    "dark": {
        "page": "#000000", "surface": "#0c0c0c", "ink": "#f2f2f2", "muted": "#a3a3a3", "rule": "#262626",
        "axis": "#6e6e6e", "accent": "#7cb8ff", "accent-soft": "#0d2036", "hover": "#161616",
        "tip": "#1c1c1c",
        "header": "rgb(0 0 0 / 0.78)",
        "stage": "#0c0c0c", "stage-ink": "#f5f5f5", "stage-muted": "#a3a3a3", "stage-rule": "#222222",
        "stage-chip": "#171717",
        "model": "#338ced", "operator": "#f47a35", "sun": "#ffc247",
        "up": "#ff8a86", "down": "#7cb8ff", "up-stage": "#ff9a96", "down-stage": "#8cc2ff",
        "good": "#3ecb55", "bad": "#ff8a86", "warn": "#f5b84a", "warn-soft": "#2b1f06",
    },
}

# One accent per region, in region order. Always shown beside the name, never on its own.
ACCENTS = {
    "light": dict(zip(REGIONS, ("#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac"), strict=True)),
    "dark": dict(zip(REGIONS, ("#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b"), strict=True)),
}
SOURCES = {
    "light": {"model": "#257de0", "operator": "#f47230", "naive_48h": "#00b894", "naive_168h": "#f2a600"},
    "dark": {"model": "#338ced", "operator": "#e76624", "naive_48h": "#00a888", "naive_168h": "#d28e05"},
}
# Stack order, bottom to top. Checked with the palette validator for colour-blind readers.
FUELS = ("Natural gas", "Coal", "Nuclear", "Wind", "Solar", "Hydro", "Battery storage", "Other")
FUEL_COLORS = {
    "light": dict(zip(FUELS, ("#e8713a", "#8c3f2b", "#6a4ce2", "#00a888", "#dda000", "#257de0", "#d6488a",
                              "#9c9c9c"), strict=True)),
    "dark": dict(zip(FUELS, ("#e8661f", "#a8483c", "#9887ef", "#00a888", "#c49000", "#338ced", "#e05c9a",
                             "#7c7c7c"), strict=True)),
}


def css_variables(mode: str) -> str:
    values = {**SCALE, **COLORS[mode], "font": FONT, "font-head": FONT_HEAD}
    return ":root{" + "".join(f"--{name}:{value};" for name, value in values.items()) + "}"


def plotly_template(mode: str) -> go.layout.Template:
    """The one look for every Plotly chart: no upright grid lines, quiet level ones."""
    c = COLORS[mode]
    return go.layout.Template(layout={
        "font": {"family": FONT, "size": 13, "color": c["ink"]},
        "paper_bgcolor": c["page"],
        "plot_bgcolor": "rgba(0,0,0,0)",
        "colorway": list(SOURCES[mode].values()),
        "xaxis": {"showgrid": False, "zeroline": False, "linecolor": c["rule"], "ticks": "outside",
                  "tickcolor": c["rule"], "tickfont": {"color": c["muted"]}, "automargin": True,
                  "spikecolor": c["axis"], "spikethickness": 1, "spikedash": "dot"},
        "yaxis": {"gridcolor": c["rule"], "gridwidth": 1, "zerolinecolor": c["axis"],
                  "tickfont": {"color": c["muted"]}, "automargin": True},
        "hovermode": "x unified",
        "hoverlabel": {"bgcolor": c["tip"], "bordercolor": c["rule"],
                       "font": {"family": FONT, "color": c["ink"]}},
        "legend": {"orientation": "h", "x": 0, "xanchor": "left", "y": 1.02, "yanchor": "bottom",
                   "title": {"text": ""}, "traceorder": "normal"},
        "margin": {"t": 40, "l": 8, "r": 8, "b": 8},
    })
