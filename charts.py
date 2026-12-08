"""Chart styling shared by the dashboard (Plotly)."""

from __future__ import annotations

import plotly.graph_objects as go


# ---- palette (validated: dataviz reference palette, light mode) ------------
BLUE, ORANGE = "#257de0", "#f47230"
INK, INK2, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"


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
