"""Bay Wheels dashboard. Run with `make dashboard` (reads the DuckDB file at BWA_DB)."""

from __future__ import annotations

import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from bwa.assistant import agent, guard, schema
from bwa.assistant.llm import client_from_env
from bwa.config import db_path

st.set_page_config(page_title="Bay Wheels analytics", layout="wide")

DB = db_path()
REGIONS = ["San Francisco", "East Bay", "San Jose"]
PAGES = ["Overview", "Demand", "Rebalancing", "Backtest", "Data quality", "Ask the data"]


@st.cache_resource
def connection():
    return guard.open_readonly(DB)


@st.cache_data(show_spinner=False)
def q(sql: str, params: tuple = ()):
    return connection().cursor().execute(sql, list(params)).df()


if not DB.exists():
    st.error(f"No warehouse at {DB}. Run `make run-sample` (or the real-data steps) first.")
    st.stop()

st.sidebar.title("Bay Wheels")
page = st.sidebar.radio("Page", PAGES)
regions = st.sidebar.multiselect("Regions", REGIONS, default=REGIONS)
region_list = regions or REGIONS
span = q("select min(date_day) as a, max(date_day) as b from analytics.agg_daily_demand").iloc[0]
st.sidebar.caption(f"Data: {span.a:%Y-%m-%d} to {span.b:%Y-%m-%d}")


def overview() -> None:
    st.header("Overview")
    k = q(
        """select count(*) as trips,
                  avg(case when member_casual = 'member' then 1 else 0 end) as member_share,
                  avg(case when rideable_type = 'electric_bike' then 1 else 0 end) as ebike_share,
                  median(duration_min) as median_min
           from core.fact_trip where list_contains(?, start_region)""",
        (region_list,),
    ).iloc[0]
    rej = (
        q("select sum(rejected_rows) / sum(raw_rows) as r from quality.quality_batch_summary")
        .iloc[0]
        .r
    )
    c = st.columns(5)
    c[0].metric("Trips", f"{int(k.trips):,}")
    c[1].metric("Member share", f"{k.member_share:.1%}")
    c[2].metric("E-bike share", f"{k.ebike_share:.1%}")
    c[3].metric("Median trip", f"{k.median_min:.1f} min")
    c[4].metric("Rows quarantined", f"{rej:.2%}")

    daily = q(
        """select d.date_day, count(f.ride_id) as trips, any_value(a.sf_precip_mm) as sf_precip_mm
           from analytics.agg_daily_demand a
           join core.dim_date d using (date_key)
           left join core.fact_trip f
             on f.start_date_key = a.date_key and list_contains(?, f.start_region)
           group by 1 order by 1""",
        (region_list,),
    )
    fig = go.Figure()
    fig.add_bar(
        x=daily.date_day,
        y=daily.sf_precip_mm,
        name="SF rain (mm)",
        yaxis="y2",
        marker_color="rgba(80,130,200,0.35)",
    )
    fig.add_scatter(x=daily.date_day, y=daily.trips, name="Trips", mode="lines")
    fig.update_layout(
        height=380,
        margin=dict(t=30, b=10),
        yaxis=dict(title="Trips"),
        yaxis2=dict(title="Rain (mm)", overlaying="y", side="right", showgrid=False),
        legend=dict(orientation="h"),
    )
    st.plotly_chart(fig, width="stretch")
    st.dataframe(
        q(
            """select strftime(started_at, '%Y-%m') as month, count(*) as trips,
                      round(100 * avg(case when member_casual = 'member' then 1 else 0 end), 1) as member_pct,
                      round(100 * avg(case when rideable_type = 'electric_bike' then 1 else 0 end), 1) as ebike_pct
               from core.fact_trip where list_contains(?, start_region) group by 1 order by 1""",
            (region_list,),
        ),
        hide_index=True,
        width="stretch",
    )


def demand() -> None:
    st.header("Demand patterns")
    heat = q(
        """with days as (select iso_day_of_week, day_name, count(*) as n
                         from core.dim_date where in_trip_range group by 1, 2)
           select d.iso_day_of_week, d.day_name, f.start_hour, count(*) / any_value(x.n) as trips_per_day
           from core.fact_trip f
           join core.dim_date d on d.date_key = f.start_date_key
           join days x on x.iso_day_of_week = d.iso_day_of_week
           where list_contains(?, f.start_region)
           group by 1, 2, 3 order by 1, 3""",
        (region_list,),
    )
    pivot = heat.pivot(index="day_name", columns="start_hour", values="trips_per_day")
    order = heat.drop_duplicates("iso_day_of_week").sort_values("iso_day_of_week").day_name
    fig = px.imshow(
        pivot.loc[list(order)],
        aspect="auto",
        color_continuous_scale="Blues",
        labels=dict(x="Hour", y="", color="Trips / day"),
    )
    fig.update_layout(height=320, margin=dict(t=10, b=10))
    st.subheader("Average trip starts per day, by weekday and hour")
    st.plotly_chart(fig, width="stretch")

    hourly = q(
        """with days as (select day_type, count(*) as n from core.dim_date where in_trip_range group by 1)
           select d.day_type, f.member_casual, f.start_hour, count(*) / any_value(x.n) as trips_per_day
           from core.fact_trip f
           join core.dim_date d on d.date_key = f.start_date_key
           join days x on x.day_type = d.day_type
           where list_contains(?, f.start_region)
           group by 1, 2, 3 order by 3""",
        (region_list,),
    )
    fig = px.line(
        hourly,
        x="start_hour",
        y="trips_per_day",
        color="member_casual",
        facet_col="day_type",
        labels=dict(start_hour="Hour", trips_per_day="Trips / day"),
    )
    fig.update_layout(height=320, margin=dict(t=30, b=10))
    st.subheader("Members commute, casual riders ride midday")
    st.plotly_chart(fig, width="stretch")

    st.subheader("Rain effect (same region, day type and hour)")
    st.dataframe(
        q(
            """select region,
                      round(100 * (sum(rain_hours * avg_trips_rain) / sum(rain_hours * avg_trips_dry) - 1), 1)
                          as change_in_rain_pct,
                      sum(rain_hours) as rain_hours
               from analytics.agg_weather_effect
               where rain_hours > 0 and dry_hours > 0 and list_contains(?, region)
               group by 1 order by 1""",
            (region_list,),
        ),
        hide_index=True,
    )


def rebalancing() -> None:
    st.header("Rebalancing targets")
    day_type = st.radio("Day type", ["weekday", "weekend_holiday"], horizontal=True)
    t = q(
        """select * from ops.rebalancing_targets
           where day_type = ? and list_contains(?, region) and latitude is not null""",
        (day_type, region_list),
    )
    c = st.columns(3)
    c[0].metric("Stations", len(t))
    c[1].metric("Need a mid-day visit", int((t.feasible_without_midday_visit == False).sum()))  # noqa: E712
    c[2].metric("Bikes to move per day", f"{t.avg_abs_day_net.sum():,.0f}")
    fig = px.scatter_map(
        t,
        lat="latitude",
        lon="longitude",
        color="flow_class",
        size="avg_abs_day_net",
        size_max=18,
        zoom=11,
        height=460,
        hover_name="station_name",
        hover_data=["capacity", "recommended_start_bikes", "need_bikes", "need_docks"],
        color_discrete_map={"drains": "#d62728", "fills": "#1f77b4", "balanced": "#7f7f7f"},
        map_style="carto-positron",
    )
    fig.update_layout(margin=dict(t=0, b=0, l=0, r=0))
    st.plotly_chart(fig, width="stretch")

    st.subheader("Station detail")
    names = t.sort_values("station_name")
    choice = st.selectbox(
        "Station",
        names.station_id,
        format_func=lambda s: names.set_index("station_id").station_name[s],
    )
    row = t.set_index("station_id").loc[choice]
    prof = q(
        """select h.hour, avg(h.net_flow) as avg_net
           from ops.fct_station_hour h join core.dim_date d using (date_key)
           where h.station_id = ? and d.day_type = ? and d.in_trip_range
           group by 1 order by 1""",
        (choice, day_type),
    )
    start = row.recommended_start_bikes
    prof["bikes_if_started_at_target"] = (start if start == start else 0) + prof.avg_net.cumsum()
    fig = px.line(
        prof,
        x="hour",
        y="bikes_if_started_at_target",
        markers=True,
        labels=dict(hour="Hour", bikes_if_started_at_target="Bikes on an average day"),
    )
    fig.add_hline(y=0, line_dash="dot", annotation_text="empty")
    if row.capacity == row.capacity:
        fig.add_hline(y=row.capacity, line_dash="dot", annotation_text="full")
    fig.update_layout(height=320, margin=dict(t=10, b=10))
    st.plotly_chart(fig, width="stretch")
    st.caption(
        f"Capacity {row.capacity}, recommended start {start}. On an 80th-percentile day the "
        f"station needs {row.need_bikes} bikes and {row.need_docks} free docks at the start."
    )
    st.dataframe(
        t[
            [
                "station_id",
                "station_name",
                "flow_class",
                "capacity",
                "recommended_start_bikes",
                "need_bikes",
                "need_docks",
                "feasible_without_midday_visit",
                "expected_failure_rate",
            ]
        ].sort_values("expected_failure_rate", ascending=False),
        hide_index=True,
        width="stretch",
    )


def backtest() -> None:
    st.header("Backtest on held-out weeks")
    bt = q("select * from ops.rebalancing_backtest order by failure_rate desc")
    st.caption(
        f"Targets fit on {bt.train_start[0]:%Y-%m-%d} to the day before {bt.test_start[0]:%Y-%m-%d}; "
        f"scored {bt.test_start[0]:%Y-%m-%d} to {bt.test_end[0]:%Y-%m-%d}."
    )
    fig = px.bar(
        bt,
        x="policy",
        y=["empty_rate", "full_rate"],
        barmode="stack",
        labels=dict(value="Share of station-days", variable=""),
    )
    fig.update_layout(height=340, margin=dict(t=10, b=10))
    st.plotly_chart(fig, width="stretch")
    st.dataframe(bt, hide_index=True, width="stretch")


def quality() -> None:
    st.header("Data quality")
    st.dataframe(
        q("select * from quality.quality_batch_summary order by source_file"),
        hide_index=True,
        width="stretch",
    )
    reasons = q(
        "select reason, sum(n_rows) as n_rows from quality.quality_reason_counts group by 1 order by 2"
    )
    fig = px.bar(reasons, x="n_rows", y="reason", orientation="h")
    fig.update_layout(height=320, margin=dict(t=10, b=10))
    st.plotly_chart(fig, width="stretch")
    st.subheader("Sample of quarantined rows")
    st.dataframe(
        q("select * from quality.trip_quarantine order by primary_reason limit 200"),
        hide_index=True,
        width="stretch",
    )


@st.cache_resource
def assistant_context() -> str:
    return schema.build_context(connection().cursor())


def ask_page() -> None:
    st.header("Ask the data")
    client = client_from_env()
    st.caption(
        f"Model: `{client.name}`. The SQL is checked (SELECT only, allowed schemas only) and run "
        "on a read-only connection. Start Ollama with `ollama serve` and "
        "`ollama pull qwen2.5-coder:7b`, or see docs/TEXT2SQL.md for other providers."
    )
    examples = [
        "Which 5 stations have the most trip starts on weekday mornings between 7 and 9?",
        "How does the e-bike share differ between members and casual riders?",
        "Which stations need a mid-day visit on weekdays, and what is their capacity?",
    ]
    picked = st.selectbox("Examples", [""] + examples)
    question = st.text_input("Question", value=picked)
    if not question:
        return
    try:
        with st.spinner("Writing SQL..."):
            ans = agent.ask(
                question,
                client=client,
                con=connection().cursor(),
                context=assistant_context(),
                fewshot=agent.load_fewshot(),
            )
    except Exception as exc:  # model endpoint not reachable, etc.
        st.error(f"Could not reach the model: {exc}")
        return
    st.code(ans.sql or "", language="sql")
    if ans.ok:
        st.dataframe(ans.result, hide_index=True, width="stretch")
        st.caption(f"{ans.attempts} attempt(s), {ans.latency_s:.1f}s")
    else:
        st.error(ans.error)


{
    "Overview": overview,
    "Demand": demand,
    "Rebalancing": rebalancing,
    "Backtest": backtest,
    "Data quality": quality,
    "Ask the data": ask_page,
}[page]()
