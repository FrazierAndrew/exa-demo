"""
Underwriter Copilot — live web risk briefs for commercial insurance submissions.
Powered by Exa (search + contents + structured outputs).

Run:
  pip install -r requirements.txt
  export EXA_API_KEY=your-key        # free tier: 20,000 requests/month
  streamlit run app.py

If no API key is set, the app runs in Sample mode with canned data.
"""

import json
import os
import time
from datetime import datetime, timedelta, timezone

import streamlit as st

# ----------------------------------------------------------------------------
# Page setup
# ----------------------------------------------------------------------------
st.set_page_config(page_title="Underwriter Copilot — powered by Exa",
                   page_icon="", layout="wide")

st.title("Underwriter Copilot")
st.caption("Live web risk briefs for commercial submissions — powered by the "
           "[Exa API](https://exa.ai). Search • Contents • Structured Outputs")

# ----------------------------------------------------------------------------
# Sidebar
# ----------------------------------------------------------------------------
with st.sidebar:
    st.header("Configuration")
    api_key = st.text_input("Exa API key", value=os.getenv("EXA_API_KEY", ""),
                            type="password",
                            help="dashboard.exa.ai → API Keys. Free tier: 20k requests/mo.")
    live_mode = st.toggle("Live mode (call Exa API)", value=bool(api_key))
    lookback_months = st.slider("Adverse-media lookback (months)", 6, 60, 24)
    line_of_business = st.selectbox(
        "Line of business",
        ["General Liability", "Commercial Property", "Workers' Compensation",
         "Commercial Auto", "Umbrella / Excess"],
    )
    st.divider()
    st.markdown(
        "**How it works**\n\n"
        "1. `/search` — business footprint (what they *actually* do)\n"
        "2. `/search` + date filters — adverse media & incident scan\n"
        "3. `/search` + `output_schema` — structured, cited risk brief"
    )

# ----------------------------------------------------------------------------
# Inputs
# ----------------------------------------------------------------------------
col_a, col_b = st.columns([2, 1])
with col_a:
    business_name = st.text_input("Business name",
                                  placeholder="e.g. Bluebonnet Commercial Roofing")
with col_b:
    website = st.text_input("Website (optional)", placeholder="bluebonnetroofing.com")

stated_ops = st.text_input(
    "Operations as stated on the application (optional)",
    placeholder="e.g. 'Office-based bakery, no delivery'",
    help="The copilot flags discrepancies between the application and the live web.",
)

run = st.button("Generate risk brief", type="primary",
                disabled=not business_name)

# ----------------------------------------------------------------------------
# Exa calls
# ----------------------------------------------------------------------------
# JSON Schema for the structured brief. Exa search output_schema constraints:
# max nesting depth 2, max 10 total properties.
BRIEF_SCHEMA = {
    "type": "object",
    "properties": {
        "operations_summary": {
            "type": "string",
            "description": "2-3 sentences: what this business actually does, "
                           "based on live web evidence."},
        "naics_guess": {
            "type": "string",
            "description": "Most likely NAICS code and title."},
        "likely_exposures": {
            "type": "array", "items": {"type": "string"},
            "description": "Top 3-5 underwriting exposures for this risk."},
        "adverse_findings": {
            "type": "array", "items": {"type": "string"},
            "description": "Lawsuits, OSHA/regulatory actions, fires, recalls, "
                           "or serious complaints found on the web. Empty if none."},
        "questions_for_agent": {
            "type": "array", "items": {"type": "string"},
            "description": "Discrepancies between the stated operations and web "
                           "evidence, phrased as questions back to the agent."},
        "overall_risk_flag": {
            "type": "string",
            "description": "One of: LOW, MODERATE, ELEVATED, DECLINE-REVIEW."},
    },
    "required": ["operations_summary", "likely_exposures", "overall_risk_flag"],
}


def run_live_pipeline(exa, name, site, lob, stated, lookback):
    """Three Exa calls. Returns (footprint_results, adverse_results, brief, timings)."""
    timings = {}

    # -- Step 1: business footprint --------------------------------------
    t0 = time.time()
    kwargs = {"num_results": 5, "type": "auto",
              "contents": {"highlights": True}}
    if site:
        kwargs["include_domains"] = [site.replace("https://", "").replace("http://", "").strip("/")]
    footprint = exa.search(f"{name} company services what they do locations", **kwargs)
    timings["footprint"] = time.time() - t0

    # -- Step 2: adverse media / incident scan ---------------------------
    t0 = time.time()
    since = (datetime.now(timezone.utc) - timedelta(days=30 * lookback)).strftime("%Y-%m-%d")
    adverse = exa.search(
        f'"{name}" lawsuit OR OSHA OR violation OR fire OR recall OR fined OR injury',
        type="auto", num_results=8, start_published_date=since,
        contents={"highlights": True},
    )
    timings["adverse"] = time.time() - t0

    # -- Step 3: structured risk brief (search + output_schema) ----------
    t0 = time.time()
    stated_line = f' The agent\'s application states: "{stated}".' if stated else ""
    brief_resp = exa.search(
        f"Underwriting research on the business '{name}'"
        + (f" (website: {site})" if site else "")
        + f" for a {lob} policy.{stated_line}",
        type="auto",
        system_prompt=(
            "You are preparing a commercial insurance underwriting risk brief. "
            "Use only web evidence. Be specific and conservative; if evidence is "
            "thin, say so. Flag any mismatch between stated operations and what "
            "the web shows."),
        output_schema=BRIEF_SCHEMA,
    )
    timings["brief"] = time.time() - t0

    brief = None
    if getattr(brief_resp, "output", None) and brief_resp.output.content:
        content = brief_resp.output.content
        brief = json.loads(content) if isinstance(content, str) else content

    return footprint, adverse, brief, timings


# ---------------------- ------------------------------------------------------
# Sample data — offline fallback 
# ----------------------------------------------------------------------------
SAMPLE_BRIEF = {
    "operations_summary": (
        "Bluebonnet Commercial Roofing is an Austin, TX contractor doing "
        "commercial flat-roof installation and repair. Web evidence (site "
        "service pages, county permit listings, customer reviews) shows crews "
        "also perform residential steep-slope work and 24/7 emergency tarping — "
        "beyond the commercial-only scope on the application."),
    "naics_guess": "238160 — Roofing Contractors",
    "likely_exposures": [
        "Working at height — falls are the dominant loss driver for roofers",
        "Hot work: torch-applied membrane systems (fire during application)",
        "Subcontractor use per review mentions — certificate tracking needed",
        "Commercial auto: fleet of 8+ branded vehicles visible in photos",
    ],
    "adverse_findings": [
        "2024 OSHA citation (fall protection, $14,502) reported in local trade press",
        "BBB complaint pattern: 3 complaints in 18 months about incomplete work",
    ],
    "questions_for_agent": [
        "Application states commercial-only; website advertises residential "
        "steep-slope and emergency work. Please confirm operations split.",
        "Confirm torch-down membrane work and hot-work safety program.",
        "Provide subcontractor certificates: reviews reference subbed crews.",
    ],
    "overall_risk_flag": "ELEVATED",
}

SAMPLE_SOURCES = [
    {"title": "Bluebonnet Roofing — Services", "url": "https://bluebonnetroofing.example/services",
     "published": "2026-03-02", "highlight": "…full-service commercial and residential roofing, "
     "including emergency tarping, available 24/7 across Central Texas…"},
    {"title": "Austin trade weekly: local contractors cited in OSHA sweep",
     "url": "https://news.example/osha-sweep", "published": "2024-11-14",
     "highlight": "…Bluebonnet Commercial Roofing received a serious citation for "
     "fall-protection violations, with a proposed penalty of $14,502…"},
    {"title": "BBB profile — Bluebonnet Commercial Roofing",
     "url": "https://bbb.example/bluebonnet", "published": "2026-01-20",
     "highlight": "…three complaints closed in the last 18 months, citing "
     "incomplete punch-list work following storm repairs…"},
]

# ----------------------------------------------------------------------------
# Render helpers
# ----------------------------------------------------------------------------
FLAG_COLORS = {"LOW": "green", "MODERATE": "blue",
               "ELEVATED": "orange", "DECLINE-REVIEW": "red"}


def render_brief(brief, sources, timings=None):
    flag = (brief.get("overall_risk_flag") or "MODERATE").upper()
    color = FLAG_COLORS.get(flag, "gray")
    st.subheader(f"Risk brief: :{color}[{flag}]")

    st.markdown(f"**What they actually do** — {brief.get('operations_summary', '—')}")
    if brief.get("naics_guess"):
        st.markdown(f"**Likely classification:** `{brief['naics_guess']}`")

    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**Likely exposures**")
        for e in brief.get("likely_exposures", []):
            st.markdown(f"- {e}")
        st.markdown("**Adverse findings**")
        findings = brief.get("adverse_findings", [])
        if findings:
            for f in findings:
                st.markdown(f"- ⚠️ {f}")
        else:
            st.markdown("- None surfaced in lookback window")
    with c2:
        st.markdown("**Questions back to the agent** *(discrepancy check)*")
        for q in brief.get("questions_for_agent", []):
            st.markdown(f"- ❓ {q}")

    with st.expander(f"Sources & citations ({len(sources)})", expanded=False):
        for s in sources:
            st.markdown(f"**[{s['title']}]({s['url']})** · {s.get('published', 'n.d.')}")
            if s.get("highlight"):
                st.caption(f"“…{s['highlight'][:280]}…”")

    if timings:
        total = sum(timings.values())
        st.caption(f"footprint {timings['footprint']:.1f}s · adverse scan "
                   f"{timings['adverse']:.1f}s · structured brief {timings['brief']:.1f}s "
                   f"· **total {total:.1f}s**")

    md = [f"# Risk brief — {business_name} ({line_of_business})",
          f"Flag: {flag}", "",
          brief.get("operations_summary", ""), "",
          "## Exposures", *[f"- {e}" for e in brief.get("likely_exposures", [])],
          "## Adverse findings", *[f"- {f}" for f in brief.get("adverse_findings", [])],
          "## Questions for agent", *[f"- {q}" for q in brief.get("questions_for_agent", [])],
          "## Sources", *[f"- {s['title']} — {s['url']}" for s in sources]]
    st.download_button("Export brief (Markdown)", "\n".join(md),
                       file_name=f"risk_brief_{business_name.replace(' ', '_')}.md")


def results_to_sources(*result_sets):
    seen, out = set(), []
    for rs in result_sets:
        for r in getattr(rs, "results", []) or []:
            if r.url in seen:
                continue
            seen.add(r.url)
            hl = ""
            if getattr(r, "highlights", None):
                hl = r.highlights[0]
            out.append({"title": r.title or r.url, "url": r.url,
                        "published": (r.published_date or "")[:10],
                        "highlight": hl})
    return out


# ----------------------------------------------------------------------------
# Main
# ----------------------------------------------------------------------------
if run:
    if live_mode and api_key:
        try:
            from exa_py import Exa
            exa = Exa(api_key=api_key)
            with st.status("Researching on the live web via Exa…", expanded=True) as status:
                st.write("1/3 · `/search` — business footprint")
                footprint, adverse, brief, timings = run_live_pipeline(
                    exa, business_name, website, line_of_business,
                    stated_ops, lookback_months)
                st.write("2/3 · `/search` + date filter — adverse media scan")
                st.write("3/3 · `/search` + `output_schema` — structured brief")
                status.update(label="Brief ready", state="complete")
            if brief:
                render_brief(brief, results_to_sources(footprint, adverse), timings)
            else:
                st.warning("Structured output was empty — showing raw sources.")
                for s in results_to_sources(footprint, adverse):
                    st.markdown(f"- [{s['title']}]({s['url']})")
        except Exception as e:
            st.error(f"Live call failed ({e}). Falling back to sample data.")
            render_brief(SAMPLE_BRIEF, SAMPLE_SOURCES)
    else:
        st.info("Sample mode — using canned data (no API key / live mode off).")
        render_brief(SAMPLE_BRIEF, SAMPLE_SOURCES)
else:
    st.markdown(
        "> **Try it:** enter any real business — a roofing contractor, a "
        "restaurant group, a trucking company — and compare the brief against "
        "what its application would say.")
