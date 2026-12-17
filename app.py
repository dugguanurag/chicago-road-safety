"""Two business views. Pipeline status and quality details stay in the CLI."""
import json
import os
import streamlit as st
from dashboard import charts, queries
from pipeline.common import WORK, DATA

st.set_page_config(page_title='Chicago · Road safety', page_icon='↗', layout='wide')
st.html("""
<style>
[data-testid="stHeader"] {display:none}
.block-container {max-width:1460px;padding:.75rem clamp(1rem,3vw,2.7rem) .8rem}
[data-testid="stVerticalBlock"] {gap:.52rem}
[data-testid="stHorizontalBlock"] {gap:.8rem}
[class*="st-key-panel-"],[data-testid="stMetric"] {
  background:white;border:1px solid #dfe7ef!important;border-radius:12px!important;
  box-shadow:0 2px 3px #18375005}
[class*="st-key-panel-"] {padding:10px 16px 6px;gap:6px!important}
[data-testid="stMetric"] {padding:8px 16px}
[data-testid="stMetricLabel"] p {color:#465f77;font-weight:500;font-size:.85rem}
[data-testid="stMetricValue"] {font-size:clamp(23px,2.15vw,31px);font-weight:680;letter-spacing:-.7px;line-height:1.22}
.eyebrow {color:#225eb1;font-size:10px;letter-spacing:1.9px;font-weight:750;margin:0 0 2px}
.main-title {font-weight:720;letter-spacing:-1px;font-size:28px;line-height:1.14;color:#122d47}
.chart-heading {display:flex;justify-content:space-between;align-items:center;gap:4px 12px;flex-wrap:wrap}
.chart-title {font-weight:680;letter-spacing:-.27px;font-size:16px}
.chart-note {font-size:12px;color:#516982;line-height:1.35;margin-top:3px}
.legend {display:flex;gap:3px 11px;flex-wrap:wrap;font-size:12px;color:#334e68;align-items:center}
.legend span {display:inline-flex;align-items:center;gap:4px;white-space:nowrap}
.legend i {display:inline-block;width:10px;height:10px;border-radius:2px}
.legend .dash {width:23px;border-top:2px dashed #60748C;height:0}
[data-testid="stButtonGroup"] button {min-height:36px;font-size:14px}
[data-testid="stWidgetLabel"] p {font-size:13px;color:#45607a}
@media(max-width:750px){.block-container {padding:.8rem} .main-title {font-size:25px}
[class*="st-key-panel-"] {padding:11px 9px 7px}}
</style>
""")
preview = os.environ.get('PREVIEW') == '1'
pointer = WORK / 'current.json'


def snapshot():
    if preview:
        return DATA / 'preview'
    if pointer.exists():
        return WORK / 'snapshots' / json.loads(pointer.read_text())['run_id'] / 'gold'
    return None


@st.fragment(run_every=None if preview else '10s')
def refresh(last):
    if snapshot() != last:
        st.rerun()


folder = snapshot()
refresh(folder)
brand = 'CHICAGO &nbsp; / &nbsp; ROAD SAFETY' + (' &nbsp; · &nbsp; STATIC PREVIEW' if preview else '')
if folder is None:
    st.title('Chicago road safety')
    st.write('Preparing the first report. It will open automatically when the data is ready.')
    st.stop()

head, nav = st.columns([1.2,1],vertical_alignment='center')
with nav:
    page = st.segmented_control('Report', ['Vehicle safety','Road user vulnerability'],
               default='Vehicle safety', required=True, label_visibility='collapsed',width='stretch')
motor = page == 'Vehicle safety'
mode = 'vehicle' if motor else 'people'
with head:
    st.html(f'<div class="eyebrow">{brand}</div><div class="main-title">{page}</div>')

with queries.connect(folder) as c:
    (low,high), options = queries.filters(c,mode)
    a,b = st.columns(2)
    with a:
        dates = st.date_input('Crash dates', (low,high), min_value=low,max_value=high,
                              format='DD/MM/YYYY',key=mode+'_dates')
    with b:
        all_text = 'All vehicle types' if motor else 'All road users'
        choice = st.selectbox('Vehicle type' if motor else 'Road user type', options,
             format_func=lambda x: all_text if x=='*' else charts.pretty(x,motor),key=mode+'_type')
    if len(dates)!=2:
        st.info('Choose an end date to complete the range.')
        st.stop()
    values, one, two, three = (queries.vehicle if motor else queries.people)(c,*dates,choice)

if motor:
    labels=['Crashes','Motor vehicles','Serious injury rate','Occupant fatalities']
    descriptions=['Distinct crashes involving a selected motor vehicle.',
                  'Motor vehicles with a recorded vehicle ID. Includes parked vehicles.',
                  'Incapacitating or fatal injuries divided by linked people with known outcomes.',
                  'People with a fatal injury linked to the selected vehicles.']
    rates=[2]
else:
    labels=['People involved','Injury rate','Pedestrian injury rate','Cyclist injury rate']
    descriptions=['All valid people including those with unknown outcomes.',
                  'Any injury including reported injuries and fatalities, among known outcomes.',
                  'Share of pedestrians injured. A dash means no eligible pedestrians in the selection.',
                  'Share of cyclists injured. A dash means no eligible cyclists in the selection.']
    rates=[1,2,3]

for i,(col,label,value) in enumerate(zip(st.columns(4),labels,values)):
    rendered='—' if value is None else (f'{value:.2%}' if i in rates else f'{int(value):,}')
    col.metric(label,rendered,help=descriptions[i])


def legend(pairs):
    return ''.join(f'<span><i style="background:{color}"></i>{label}</span>' for label,color in pairs)


def panel(title,note,frame,plot,key,labels=''):
    with st.container(key='panel-'+key,border=False):
        st.html(f'<div class="chart-heading"><div class="chart-title">{title}</div>'
                f'<div class="legend">{labels if not frame.empty else ""}</div></div>'
                f'<div class="chart-note">{note}</div>')
        if frame.empty:
            st.caption('No eligible observations in this selection.')
        else:
            st.plotly_chart(plot(frame),theme=None,width='stretch',key=mode+key,
                            config={'displayModeBar':False,'responsive':True},alt=title)


l,r=st.columns(2)
if motor:
    note='Up to eight common types. Orange marks the highest rate among named types.'
    if choice!='*':
        note='People with a known injury outcome in the selected vehicle type.'
    with l:
        panel('Serious injury rate by vehicle type',note,one,charts.ranking,'type')
    with r:
        panel('Serious injury rate by maneuver',
              'Up to eight common maneuvers. Gray marks other and unknown responses.',
              two,lambda df:charts.ranking(df,True),'maneuver')
    _,avg=charts.monthly(three,*dates)
    avg_label='' if avg is None else f'<span><i class="dash"></i>Full-month average &nbsp;<b>{avg:,.0f}</b></span>'
    panel('Monthly crashes','Each crash counts once. The average requires at least two full months.',
          three,lambda df: charts.line(df,*dates),'trend',avg_label)
    st.caption('Serious injuries include incapacitating and fatal injuries. Rates describe people in recorded crashes with known outcomes.')
else:
    with l:
        panel('Injury rate by age','Only people with a known age and injury outcome are included.',
              one,charts.bars,'age')
    with r:
        panel('Injury severity by road user','Each bar represents 100% of one group. Hover for counts and percentages.',
              two,charts.stack,'severity',legend([(k,v) for k,v in charts.SEVERITY.items() if k in set(two.severity)]))
    panel('Injury rate by safety equipment','Only cases with recorded use or non-use are shown. The comparison does not establish cause.',
          three,lambda df:charts.bars(df,True),'equipment',
          legend([(k,v) for k,v in [('Used',charts.TEAL),('Not used',charts.ORANGE)] if k in set(three.use_status)]))
    st.caption('Injury rates exclude unknown outcomes. A dash means the filter leaves no eligible people in that group.')
st.caption('Chicago Police Department  ·  '
           '[Traffic Crashes – Vehicles](https://data.cityofchicago.org/d/68nd-jvt3)  ·  '
           '[Traffic Crashes – People](https://data.cityofchicago.org/d/u6pd-qa9d)')
