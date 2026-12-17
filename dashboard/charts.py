"""Six interactive views. Rates are fractions throughout, formatted at display time."""
import plotly.graph_objects as go
import pandas as pd

INK, BLUE, TEAL, ORANGE = '#163252', '#2464C9', '#087D79', '#D9613B'
GRID = '#E7EDF3'
SHORT = {
    'PASSENGER':'Passenger car', 'SPORT UTILITY VEHICLE (SUV)':'SUV',
    'TRUCK - SINGLE UNIT':'Single-unit truck', 'BUS OVER 15 PASS.':'Bus (16+ seats)',
    'UNKNOWN/NA':'Unknown', 'BICYCLE':'Cyclist', 'NON-MOTOR VEHICLE':'Other non-motor',
    'NON-CONTACT VEHICLE':'Non-contact', 'SLOW/STOP IN TRAFFIC':'Slow or stopped',
    'PASSING/OVERTAKING':'Overtaking', 'VAN/MINI-VAN':'Van / minivan',
    'MOTORCYCLE (OVER 150CC)':'Motorcycle >150cc',
    'MOPED OR MOTORIZED BICYCLE':'Moped / motor bike', 'TRACTOR W/ SEMI-TRAILER':'Tractor + semi',
    'SINGLE UNIT TRUCK WITH TRAILER':'Truck + trailer','TRACTOR W/O SEMI-TRAILER':'Tractor only',
    'SKIDDING/CONTROL LOSS':'Loss of control','ENTERING TRAFFIC LANE FROM PARKING':'Leaving parking',
    'LEAVING TRAFFIC LANE TO PARK':'Moving to park', 'ENTER FROM DRIVE/ALLEY':'From drive / alley',
    'AVOIDING VEHICLES/OBJECTS':'Avoidance','NEGOTIATING A CURVE':'On a curve',
}


def pretty(s, vehicle=False):
    if s == 'PASSENGER' and not vehicle:
        return 'Passenger'
    return SHORT.get(s, s.capitalize())


MUTED = '#AAB9C9'
ACCENT = '#B94528'
UNSPECIFIED = {'UNKNOWN/NA', 'UNKNOWN', 'OTHER', 'OTHER/UNKNOWN'}
SEVERITY = {
    'None': '#DCE7F3', 'Reported': '#77C4C6', 'Minor': '#2567AD',
    'Severe': '#F5B456', 'Fatal': '#AD3144', 'Unknown': '#8194A8',
}


def frame(height=214):
    fig = go.Figure()
    fig.update_layout(
        template='none', height=height, paper_bgcolor='white', plot_bgcolor='white',
        margin=dict(l=4,r=14,t=5,b=4), font=dict(family='Arial, sans-serif',color=INK,size=12),
        showlegend=False, hoverlabel=dict(bgcolor='#102C45',font_color='white',bordercolor='#102C45'),
        bargap=.36, dragmode=False, uniformtext=dict(minsize=10,mode='hide'))
    fig.update_xaxes(showgrid=False,showline=False,zeroline=False,automargin=True,fixedrange=True,
                     tickfont_color='#435B74')
    fig.update_yaxes(showgrid=True,gridcolor=GRID,zeroline=False,automargin=True,fixedrange=True,
                     tickfont_color='#435B74')
    return fig


def ranking(df, dots=False):
    fig = frame()
    labels = [pretty(s,True) for s in df.label]
    named = ~df.label.isin(UNSPECIFIED)
    highest = df.loc[named, 'rate'].max()
    colors = [MUTED if not eligible else ACCENT if rate == highest and highest > 0
              else TEAL if dots else BLUE for eligible,rate in zip(named,df.rate)]
    attrs = dict(x=df.rate.tolist(), y=labels, customdata=df[['cases','n']].values.tolist(),
                 text=[f'{r:.2%}' for r in df.rate],cliponaxis=False,
                 hovertemplate='%{y}<br>%{x:.2%} serious or fatal<br>%{customdata[0]:,} of %{customdata[1]:,} people<extra></extra>')
    if dots:
        fig.add_scatter(**attrs,mode='markers+text',textposition='middle right',textfont_color=INK,
                        marker=dict(color=colors,size=11,line=dict(width=1.2,color='white')))
    else:
        fig.add_bar(**attrs,orientation='h',marker_color=colors,textposition='outside',textfont_color=INK,
                    width=min(.57,len(labels)*.105))
    fig.update_xaxes(range=[0,max(.001,df.rate.max()*1.25)],tickformat='.1%',nticks=5,showgrid=True,gridcolor=GRID)
    fig.update_yaxes(showgrid=dots,gridcolor=GRID,type='category',ticklabelstandoff=6)
    return fig


def monthly(df,start,end):
    """Include zero-count months for sparse vehicle types. Exclude partial months from the mean."""
    first = pd.Timestamp(start)
    last = pd.Timestamp(end)
    months = pd.date_range(first.replace(day=1),last.replace(day=1),freq='MS')
    totals = df.set_index('period').n.reindex(months, fill_value=0)
    full = totals[(months>=first) & ((months+pd.offsets.MonthEnd(0))<=last)]
    mean = float(full.mean()) if len(full)>=2 else None
    return totals, mean


def line(df,start,end):
    fig = frame(151)
    totals, mean = monthly(df,start,end)
    if mean is not None:
        fig.add_hline(y=mean,line_color='#60748C',line_width=1.3,line_dash='dash',layer='below')
    fig.add_scatter(x=totals.index.to_list(), y=totals.to_list(),mode='lines+markers',
                    line=dict(width=2.3,color=BLUE),marker=dict(size=5,color=BLUE),
                    hovertemplate='%{x|%B %Y}<br>%{y:,} crashes<extra></extra>')
    fig.update_xaxes(type='date',tickformat='%b %Y',nticks=min(10,max(2,len(totals))))
    fig.update_yaxes(tickformat=',d',nticks=5,rangemode='nonnegative')
    # Keep tick labels inside the selected dates even when the axis has end padding.
    step = max(1, (len(totals) + 8)//9)
    fig.update_xaxes(tickmode='array',tickvals=totals.index[::step].to_list())
    return fig


def bars(df, gear=False):
    fig = frame(165 if gear else 214)
    for label, color in ([('Used',TEAL),('Not used',ORANGE)] if gear else [('Injured',BLUE)]):
        part = df[df.use_status==label] if gear else df
        if part.empty:
            continue
        if not gear:
            peak=part.rate.max()
            color=[ACCENT if r==peak and peak>0 else BLUE for r in part.rate]
        fig.add_bar(x=part.label.tolist(),y=part.rate.tolist(),name=label,marker_color=color,
                    text=[f'{r:.1%}' for r in part.rate],textposition='outside',cliponaxis=False,
                    customdata=part[['cases','n']].values.tolist(),
                    hovertemplate='%{x} · '+label+'<br>%{y:.2%}<br>%{customdata[0]:,} of %{customdata[1]:,} people<extra></extra>')
    fig.update_layout(barmode='group',bargroupgap=.075,bargap=.45 if gear else .29)
    fig.update_xaxes(type='category')
    fig.update_yaxes(tickformat='.0%',range=[0,max(.01,df.rate.max()*1.21)],nticks=5)
    return fig


def stack(df):
    fig = frame()
    order=df.groupby('person_type').n.sum().sort_values().index.to_list()
    for name,color in SEVERITY.items():
        subset=df[df.severity==name].set_index('person_type').reindex(order,fill_value=0)
        if not subset.n.sum():
            continue
        fig.add_bar(y=[pretty(s) for s in order], x=subset.share.to_list(),orientation='h',name=name,
                    marker_color=color,customdata=subset.n.to_list(),
                    text=[f'{v:.1%}' if v>=.12 else '' for v in subset.share],
                    textposition='inside',insidetextanchor='middle',textangle=0,
                    insidetextfont=dict(size=11,color='white' if name in ('Minor','Fatal') else '#112A43'),
                    hovertemplate='%{y} · '+name+'<br>%{x:.2%} (%{customdata:,} people)<extra></extra>')
    fig.update_layout(barmode='stack',bargap=.3)
    fig.update_xaxes(range=[0,1.005],tickformat='.0%',tickmode='array',tickvals=[0,.25,.5,.75,1])
    fig.update_layout(margin_r=24)
    fig.update_yaxes(showgrid=False,ticklabelstandoff=6)
    return fig
