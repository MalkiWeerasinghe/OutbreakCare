"""Chart builders shared by the dashboard (Plotly)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import plotly.graph_objects as go

from outbreakcare import config as cfg
from outbreakcare.ontology import HealthState as H, Placement

# ---- palette (validated: dataviz reference palette, light mode) ------------
BLUE, ORANGE, AQUA = "#257de0", "#f47230", "#00b894"
INK, INK2, GRID, AXIS, NEUTRAL = "#191919", "#666666", "#e7e7e7", "#c2c2c2", "#c9c9c9"
SEQ_BLUE = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]
MAP_GROUPS = [  # (label, states, colour)
    ("Susceptible", [H.SUSCEPTIBLE], NEUTRAL),
    ("Infected", [H.EXPOSED, H.PRESYMPTOMATIC, H.ASYMPTOMATIC, H.MILD, H.SEVERE, H.CRITICAL], ORANGE),
    ("Recovered", [H.RECOVERED], BLUE),
    ("Dead", [H.DEAD], INK),
]
POLICY_SHADE = ["rgba(0,0,0,0)", "rgba(25,25,25,0.05)", "rgba(25,25,25,0.10)", "rgba(25,25,25,0.17)"]
POLICY_SHORT = ["Normal", "Masks", "Schools/WFH", "Curfew"]


def style(fig: go.Figure, title: str, height: int = 340, ytitle: str = "") -> go.Figure:
    fig.update_layout(
        title=dict(text=title, font=dict(size=15, color=INK), x=0, xanchor="left"),
        height=height, margin=dict(l=10, r=10, t=50, b=10),
        plot_bgcolor="white", paper_bgcolor="white", font=dict(color=INK2, size=12),
        hovermode="x unified", legend=dict(orientation="h", y=1.02, yanchor="bottom", x=1, xanchor="right"),
    )
    fig.update_xaxes(showgrid=False, linecolor=AXIS, title="Day", zeroline=False)
    fig.update_yaxes(gridcolor=GRID, linecolor=AXIS, zeroline=False, title=ytitle, rangemode="tozero")
    return fig


def add_policy_bands(fig: go.Figure, ts: pd.DataFrame) -> None:
    """Shade the background by policy level so curves can be read against decisions."""
    level, start = ts["policy_level"].iloc[0], 0
    for i in range(1, len(ts) + 1):
        if i == len(ts) or ts["policy_level"].iloc[i] != level:
            if level > 0:
                label = POLICY_SHORT[level] if i - start >= 7 else ""   # label only bands of a week or more
                fig.add_vrect(x0=start - 0.5, x1=i - 0.5, fillcolor=POLICY_SHADE[level], line_width=0,
                              layer="below", annotation_text=label,
                              annotation_position="top left", annotation_font=dict(size=10, color=INK2))
            if i < len(ts):
                level, start = ts["policy_level"].iloc[i], i



def map_figure(res, day: int) -> go.Figure:
    """Schematic map of the study area with every citizen agent as a dot."""
    ts, scale = res.timeseries, res.scale
    states = res.states[day]
    places = res.placements[day]
    xy = res.map_xy
    row = ts.iloc[day]
    isolated = set(filter(None, row["isolated_zones"].split(", "))) if row["isolated_zones"] else set()
    fig = go.Figure()
    active_by_zone = res.zones.iloc[day, 1:].tolist()
    for z, zone in enumerate(cfg.ZONES):
        x, y = zone["pos"]
        iso = zone["name"] in isolated
        fig.add_shape(type="rect", x0=x + 0.02, y0=y + 0.02, x1=x + 0.98, y1=y + 0.98,
                      line=dict(color=ORANGE if iso else AXIS, width=3 if iso else 1, dash="dot" if iso else "solid"),
                      fillcolor="white", layer="below")
        fig.add_annotation(x=x + 0.05, y=y + 0.96, xanchor="left", yanchor="top", showarrow=False, align="left",
                           text=f"<b>{zone['name']}</b> · {zone['code']}<br>"
                                f"{active_by_zone[z] * scale:,} active{' · ISOLATED' if iso else ''}",
                           font=dict(size=11, color=INK), bgcolor="rgba(255,255,255,0.85)")
    for label, group, colour in MAP_GROUPS:
        mask = np.isin(states, [int(g) for g in group])
        size = 4 if label == "Susceptible" else 6
        fig.add_trace(go.Scattergl(
            x=xy[mask, 0], y=xy[mask, 1], mode="markers", name=f"{label} ({mask.sum() * scale:,})",
            marker=dict(size=size, color=colour, line=dict(width=0)), hoverinfo="skip"))
    in_care = places >= Placement.QUARANTINE_CENTRE
    fig.add_trace(go.Scattergl(x=xy[in_care, 0], y=xy[in_care, 1], mode="markers",
                               name=f"In a facility ({in_care.sum() * scale:,})",
                               marker=dict(size=9, color="rgba(0,0,0,0)", line=dict(width=1.5, color=INK)),
                               hoverinfo="skip"))
    symbols = {"hospital": "cross", "icc": "square", "qc": "diamond", "lab": "triangle-up"}
    for f in res.facilities:
        x, y = cfg.ZONES[f["zone"]]["pos"]
        fig.add_trace(go.Scatter(x=[x + 0.88], y=[y + 0.1], mode="markers", showlegend=False,
                                 marker=dict(symbol=symbols[f["type"]], size=16, color=INK,
                                             line=dict(width=2, color="white")),
                                 hovertemplate=f"<b>{f['name']}</b><br>{f['type'].upper()} agent<extra></extra>"))
    fig.update_layout(height=680, margin=dict(l=0, r=0, t=80, b=0), plot_bgcolor="white", paper_bgcolor="white",
                      legend=dict(orientation="h", y=1.0, yanchor="bottom", x=0, font=dict(size=12, color=INK2)),
                      title=dict(text=f"Day {day} · Policy: {row['policy']}", font=dict(size=15, color=INK),
                                 x=0, y=0.985, yanchor="top"))
    fig.update_xaxes(visible=False, range=[0, 3], fixedrange=True)
    fig.update_yaxes(visible=False, range=[0, 3], scaleanchor="x", fixedrange=True)
    return fig
