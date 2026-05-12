"""
TDFINSUP — Premium UI Styles
Advanced CSS theme with glassmorphism, gradients, and animations.
"""

TDFINSUP_CSS = """
<style>
/* ───────── Google Fonts ───────── */
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700;800&family=Space+Grotesk:wght@400;500;600;700&display=swap');

/* ───────── Root Variables ───────── */
:root {
  --primary:      #2563EB;
  --primary-dark: #1E40AF;
  --accent:       #7C3AED;
  --accent2:      #059669;
  --danger:       #DC2626;
  --warning:      #D97706;
  --bg-dark:      #0F172A;
  --bg-card:      rgba(30, 41, 59, 0.85);
  --text-primary: #F1F5F9;
  --text-muted:   #94A3B8;
  --border:       rgba(148, 163, 184, 0.15);
  --glow:         rgba(37, 99, 235, 0.4);
  --radius:       16px;
  --radius-sm:    10px;
  --shadow:       0 25px 50px -12px rgba(0,0,0,0.5);
  --transition:   all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
}

/* ───────── Global Reset ───────── */
html, body, [class*="css"] {
  font-family: 'Inter', system-ui, sans-serif !important;
}

.stApp {
  background: linear-gradient(135deg, #0F172A 0%, #1E1B4B 40%, #0F172A 100%) !important;
  min-height: 100vh;
}

/* ───────── Sidebar ───────── */
[data-testid="stSidebar"] {
  background: linear-gradient(180deg, #0F172A 0%, #1E1B4B 100%) !important;
  border-right: 1px solid var(--border) !important;
}

[data-testid="stSidebar"] * { color: var(--text-primary) !important; }

/* ───────── Main Content ───────── */
.main .block-container {
  padding: 1.5rem 2rem 3rem !important;
  max-width: 1400px !important;
}

/* ───────── Header / Hero ───────── */
.tdfinsup-hero {
  background: linear-gradient(135deg, #1E3A8A 0%, #7C3AED 50%, #059669 100%);
  border-radius: var(--radius);
  padding: 2.5rem 3rem;
  margin-bottom: 2rem;
  position: relative;
  overflow: hidden;
  box-shadow: var(--shadow);
}

.tdfinsup-hero::before {
  content: '';
  position: absolute;
  top: -50%; left: -50%;
  width: 200%; height: 200%;
  background: radial-gradient(circle, rgba(124,58,237,0.3) 0%, transparent 70%);
  animation: pulse 4s ease-in-out infinite;
}

@keyframes pulse {
  0%, 100% { transform: scale(1); opacity: 0.5; }
  50%       { transform: scale(1.1); opacity: 1; }
}

.tdfinsup-hero h1 {
  font-family: 'Space Grotesk', sans-serif !important;
  font-size: 2.5rem !important;
  font-weight: 700 !important;
  color: white !important;
  margin: 0 !important;
  letter-spacing: -0.5px;
  position: relative;
}

.tdfinsup-hero p {
  color: rgba(255,255,255,0.85) !important;
  font-size: 1.1rem;
  margin: 0.5rem 0 0;
  position: relative;
}

/* ───────── KPI Cards ───────── */
.kpi-card {
  background: var(--bg-card);
  backdrop-filter: blur(20px);
  -webkit-backdrop-filter: blur(20px);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  padding: 1.5rem;
  text-align: center;
  transition: var(--transition);
  position: relative;
  overflow: hidden;
}

.kpi-card::before {
  content: '';
  position: absolute;
  top: 0; left: 0; right: 0;
  height: 3px;
  background: linear-gradient(90deg, var(--primary), var(--accent));
}

.kpi-card:hover {
  transform: translateY(-4px);
  box-shadow: 0 20px 40px rgba(37, 99, 235, 0.3);
  border-color: var(--primary);
}

.kpi-value {
  font-family: 'Space Grotesk', sans-serif;
  font-size: 2.4rem;
  font-weight: 700;
  color: white;
  line-height: 1;
}

.kpi-label {
  font-size: 0.85rem;
  font-weight: 500;
  color: var(--text-muted);
  text-transform: uppercase;
  letter-spacing: 0.5px;
  margin-top: 0.4rem;
}

.kpi-delta {
  font-size: 0.8rem;
  font-weight: 600;
  margin-top: 0.3rem;
}

.kpi-delta.positive { color: #34D399; }
.kpi-delta.negative { color: #F87171; }

/* ───────── Section Cards ───────── */
.section-card {
  background: var(--bg-card);
  backdrop-filter: blur(16px);
  -webkit-backdrop-filter: blur(16px);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  padding: 1.8rem;
  margin-bottom: 1.5rem;
  box-shadow: 0 4px 24px rgba(0,0,0,0.3);
}

.section-title {
  font-family: 'Space Grotesk', sans-serif;
  font-size: 1.2rem;
  font-weight: 600;
  color: white;
  margin-bottom: 1.2rem;
  display: flex;
  align-items: center;
  gap: 0.5rem;
}

/* ───────── Metric Badges ───────── */
.metric-badge {
  display: inline-flex;
  align-items: center;
  gap: 0.3rem;
  padding: 0.25rem 0.75rem;
  border-radius: 99px;
  font-size: 0.8rem;
  font-weight: 600;
}

.badge-success { background: rgba(5,150,105,0.2); color: #34D399; border: 1px solid rgba(52,211,153,0.3); }
.badge-warning { background: rgba(217,119,6,0.2);  color: #FCD34D; border: 1px solid rgba(252,211,77,0.3); }
.badge-danger  { background: rgba(220,38,38,0.2);  color: #F87171; border: 1px solid rgba(248,113,113,0.3); }
.badge-info    { background: rgba(37,99,235,0.2);  color: #93C5FD; border: 1px solid rgba(147,197,253,0.3); }

/* ───────── Tables ───────── */
.dataframe, .stDataFrame {
  background: rgba(15, 23, 42, 0.6) !important;
  border: 1px solid var(--border) !important;
  border-radius: var(--radius-sm) !important;
  color: var(--text-primary) !important;
}

/* ───────── Buttons ───────── */
.stButton > button {
  background: linear-gradient(135deg, var(--primary), var(--accent)) !important;
  color: white !important;
  border: none !important;
  border-radius: var(--radius-sm) !important;
  font-weight: 600 !important;
  font-size: 0.9rem !important;
  padding: 0.6rem 1.5rem !important;
  transition: var(--transition) !important;
  text-transform: none !important;
  letter-spacing: 0.2px !important;
  box-shadow: 0 4px 15px rgba(37,99,235,0.4) !important;
}

.stButton > button:hover {
  transform: translateY(-2px) !important;
  box-shadow: 0 8px 25px rgba(37,99,235,0.6) !important;
}

.stButton > button:active { transform: translateY(0) !important; }

/* ───────── Form Elements ───────── */
.stSelectbox > div > div,
.stMultiSelect > div > div,
.stTextInput > div > div > input,
.stNumberInput > div > div > input,
.stTextArea textarea {
  background: rgba(30, 41, 59, 0.8) !important;
  border: 1px solid var(--border) !important;
  border-radius: var(--radius-sm) !important;
  color: var(--text-primary) !important;
  transition: var(--transition) !important;
}

.stSelectbox > div > div:focus-within,
.stTextInput > div > div > input:focus,
.stTextArea textarea:focus {
  border-color: var(--primary) !important;
  box-shadow: 0 0 0 3px rgba(37,99,235,0.2) !important;
}

/* ───────── Sliders ───────── */
.stSlider [data-baseweb="slider"] div[role="slider"] {
  background: var(--primary) !important;
}

/* ───────── Tabs ───────── */
.stTabs [data-baseweb="tab-list"] {
  background: rgba(30, 41, 59, 0.5) !important;
  border-radius: var(--radius-sm) !important;
  padding: 0.25rem !important;
  gap: 0.25rem !important;
}

.stTabs [data-baseweb="tab"] {
  border-radius: 8px !important;
  color: var(--text-muted) !important;
  font-weight: 500 !important;
  transition: var(--transition) !important;
}

.stTabs [aria-selected="true"] {
  background: linear-gradient(135deg, var(--primary), var(--accent)) !important;
  color: white !important;
  box-shadow: 0 4px 12px rgba(37,99,235,0.4) !important;
}

/* ───────── Chat ───────── */
.chat-container {
  background: var(--bg-card);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  padding: 1.5rem;
  max-height: 550px;
  overflow-y: auto;
  scroll-behavior: smooth;
}

.chat-message-user {
  background: linear-gradient(135deg, var(--primary), var(--primary-dark));
  border-radius: 18px 18px 4px 18px;
  padding: 0.9rem 1.2rem;
  margin: 0.5rem 0 0.5rem 3rem;
  color: white;
  font-size: 0.95rem;
  box-shadow: 0 4px 12px rgba(37,99,235,0.3);
}

.chat-message-assistant {
  background: rgba(30, 41, 59, 0.9);
  border: 1px solid var(--border);
  border-radius: 18px 18px 18px 4px;
  padding: 0.9rem 1.2rem;
  margin: 0.5rem 3rem 0.5rem 0;
  color: var(--text-primary);
  font-size: 0.95rem;
  line-height: 1.6;
}

.chat-avatar-user {
  width: 34px; height: 34px;
  background: linear-gradient(135deg, var(--primary), var(--accent));
  border-radius: 50%;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-weight: 700;
  color: white;
  font-size: 0.8rem;
  float: right;
  margin-left: 0.5rem;
}

.chat-avatar-tara {
  width: 34px; height: 34px;
  background: linear-gradient(135deg, var(--accent), #DB2777);
  border-radius: 50%;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 1rem;
  float: left;
  margin-right: 0.5rem;
}

/* ───────── Tool call indicators ───────── */
.tool-call-badge {
  display: inline-flex;
  align-items: center;
  gap: 0.3rem;
  padding: 0.2rem 0.6rem;
  background: rgba(124,58,237,0.2);
  border: 1px solid rgba(124,58,237,0.3);
  border-radius: 99px;
  font-size: 0.75rem;
  color: #C4B5FD;
  margin: 0.2rem 0.1rem;
  animation: fadeIn 0.3s ease;
}

@keyframes fadeIn { from { opacity: 0; transform: translateY(4px); } to { opacity: 1; transform: translateY(0); } }

/* ───────── Alerts ───────── */
.stAlert {
  border-radius: var(--radius-sm) !important;
  border-left: 4px solid var(--primary) !important;
}

/* ───────── Progress / Spinner ───────── */
.stSpinner > div {
  border-color: var(--primary) !important;
  border-top-color: transparent !important;
}

/* ───────── Expanders ───────── */
.streamlit-expanderHeader {
  background: rgba(30, 41, 59, 0.6) !important;
  border-radius: var(--radius-sm) !important;
  color: var(--text-primary) !important;
  font-weight: 600 !important;
}

/* ───────── Scrollbar ───────── */
::-webkit-scrollbar { width: 6px; height: 6px; }
::-webkit-scrollbar-track { background: rgba(15,23,42,0.5); }
::-webkit-scrollbar-thumb { background: var(--primary); border-radius: 3px; }
::-webkit-scrollbar-thumb:hover { background: var(--accent); }

/* ───────── Plotly charts dark ───────── */
.js-plotly-plot .plotly .modebar { background: transparent !important; }

/* ───────── Login card ───────── */
.login-card {
  background: var(--bg-card);
  backdrop-filter: blur(30px);
  border: 1px solid var(--border);
  border-radius: 24px;
  padding: 3rem 2.5rem;
  max-width: 440px;
  margin: 4rem auto;
  box-shadow: 0 40px 80px rgba(0,0,0,0.5);
}

.login-logo {
  font-family: 'Space Grotesk', sans-serif;
  font-size: 2rem;
  font-weight: 800;
  background: linear-gradient(135deg, #60A5FA, #A78BFA, #34D399);
  -webkit-background-clip: text;
  -webkit-text-fill-color: transparent;
  background-clip: text;
  text-align: center;
  margin-bottom: 0.25rem;
}

.login-tagline {
  text-align: center;
  color: var(--text-muted);
  font-size: 0.85rem;
  margin-bottom: 2rem;
}

/* ───────── Sidebar brand ───────── */
.sidebar-brand {
  font-family: 'Space Grotesk', sans-serif;
  font-size: 1.4rem;
  font-weight: 700;
  background: linear-gradient(135deg, #60A5FA, #A78BFA);
  -webkit-background-clip: text;
  -webkit-text-fill-color: transparent;
  background-clip: text;
  text-align: center;
  padding: 1rem 0 0.5rem;
}

.sidebar-version {
  text-align: center;
  font-size: 0.7rem;
  color: var(--text-muted);
  margin-bottom: 1.5rem;
}

.sidebar-user-card {
  background: rgba(37,99,235,0.1);
  border: 1px solid rgba(37,99,235,0.3);
  border-radius: var(--radius-sm);
  padding: 0.8rem 1rem;
  margin: 1rem 0;
}

/* ───────── Status dot ───────── */
.status-dot {
  width: 8px; height: 8px;
  border-radius: 50%;
  display: inline-block;
  margin-right: 6px;
}
.status-dot.active   { background: #34D399; box-shadow: 0 0 6px #34D399; }
.status-dot.warning  { background: #FCD34D; box-shadow: 0 0 6px #FCD34D; }
.status-dot.error    { background: #F87171; box-shadow: 0 0 6px #F87171; }
.status-dot.inactive { background: #64748B; }

/* ───────── Algorithm comparison table ───────── */
.algo-row { transition: var(--transition); }
.algo-row:hover { background: rgba(37,99,235,0.1); }
.algo-best { color: #34D399; font-weight: 700; }

/* ───────── Hide default elements ───────── */
#MainMenu, footer, header { visibility: hidden; }
[data-testid="stDecoration"] { display: none; }
</style>
"""


def inject_styles() -> None:
    """Inject premium CSS into the Streamlit app."""
    import streamlit as st
    st.markdown(TDFINSUP_CSS, unsafe_allow_html=True)


def hero_banner(title: str, subtitle: str, icon: str = "🧠") -> None:
    import streamlit as st
    st.markdown(f"""
    <div class="tdfinsup-hero">
        <h1>{icon} {title}</h1>
        <p>{subtitle}</p>
    </div>
    """, unsafe_allow_html=True)


def kpi_card(value: Any, label: str, delta: str = "", delta_positive: bool = True, prefix: str = "", suffix: str = "") -> str:
    delta_class = "positive" if delta_positive else "negative"
    delta_html = f'<div class="kpi-delta {delta_class}">{delta}</div>' if delta else ""
    return f"""
    <div class="kpi-card">
        <div class="kpi-value">{prefix}{value}{suffix}</div>
        <div class="kpi-label">{label}</div>
        {delta_html}
    </div>"""


def section_header(title: str, icon: str = "📌") -> None:
    import streamlit as st
    st.markdown(f'<div class="section-title">{icon} {title}</div>', unsafe_allow_html=True)


def status_badge(text: str, status: str = "success") -> str:
    classes = {"success": "badge-success", "warning": "badge-warning", "danger": "badge-danger", "info": "badge-info"}
    cls = classes.get(status, "badge-info")
    icons = {"success": "✅", "warning": "⚠️", "danger": "🔴", "info": "ℹ️"}
    icon = icons.get(status, "")
    return f'<span class="metric-badge {cls}">{icon} {text}</span>'
