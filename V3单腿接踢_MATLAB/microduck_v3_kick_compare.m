function result = microduck_v3_kick_compare(animate, makeFigures, exportFolder)
%MICRODUCK_V3_KICK_COMPARE Compare the two V3 single-support kick recordings.
% r = microduck_v3_kick_compare;                       % figures and animation
% r = microduck_v3_kick_compare(false,false,'data');   % metrics and CSV only
if nargin<1, animate=true; end
if nargin<2, makeFigures=true; end
if nargin<3, exportFolder=''; end
here=fileparts(mfilename('fullpath'));
profiles={'position','hd'};
for i=1:2
    p=profiles{i};
    s=load(fullfile(here,'data',[p,'_200hz.mat']));
    r=analyze(s);
    result.(p)=r;
    show_metrics(p,r.metrics);
    if ~isempty(exportFolder)
        if ~exist(exportFolder,'dir'), mkdir(exportFolder); end
        write_samples(r,fullfile(exportFolder,[p,'_speed.csv']));
    end
end
if makeFigures
    compare_plots(result);
    if animate, play_motion(result); end
end
end

function out = analyze(s)
a=s.data;
g=s.geom;
t=a.t;
N=numel(t);
leg=zeros(3,5,2,N);
feet=zeros(3,3,2,N);
site=zeros(N,3,2);
site_v=zeros(N,3,2);
head=zeros(3,5,N);
beak=zeros(3,4,N);
head_dir=zeros(N,3);
head_w=zeros(N,3);
body_dir=zeros(N,3);
pitch=zeros(N,1);
pitch_rate=zeros(N,1);
yaw=zeros(N,1);
yaw_rate=zeros(N,1);
head_yaw=zeros(N,1);
head_yaw_rate=zeros(N,1);
for k=1:N
    R=quat_matrix(a.root(k,4:7));
    pos=a.root(k,1:3).';
    v=a.base_v(k,:).';
    w=a.base_w(k,:).';
    f=R(:,1);
    body_dir(k,:)=f.';
    [yaw(k),yaw_rate(k)]=horizontal_angle(f,cross(w,f));
    for side=1:2
        q=a.q(k,:,side);
        [p,axis,e]=microduck_chain_fk(g.anchor0(:,:,side),g.axis0(:,:,side),g.foot0(:,:,side),q);
        leg(:,:,side,k)=R*p+pos*ones(1,5);
        feet(:,:,side,k)=R*e+pos*ones(1,3);
        site(k,:,side)=feet(:,1,side,k).';
        J=zeros(3,5);
        for j=1:5
            J(:,j)=cross(axis(:,j),e(:,1)-p(:,j));
        end
        site_v(k,:,side)=(v+cross(w,R*e(:,1))+R*J*a.qd(k,:,side).').';
    end
    q=a.q(k,:,3);
    [~,axis4,e4,R4]=microduck_chain_fk(g.anchor0(:,:,3),g.axis0(:,:,3),...
        [g.eye0(:),g.upper_tip0(:)],q(1:4));
    [p,~,e5]=microduck_chain_fk(g.anchor0(:,:,3),g.axis0(:,:,3),g.lower_tip0(:),q);
    head(:,:,k)=R*p+pos*ones(1,5);
    beak(:,:,k)=R*[e4,e5,p(:,5)]+pos*ones(1,4);
    direction=R4*g.head_direction0(:);
    wh=axis4*a.qd(k,1:4,3).';
    [head_yaw(k),head_yaw_rate(k)]=horizontal_angle(direction,cross(wh,direction));
    f=R*direction;
    omega=w+R*wh;
    df=cross(omega,f);
    rho=hypot(f(1),f(2));
    drho=(f(1)*df(1)+f(2)*df(2))/rho;
    pitch(k)=atan2(-f(3),rho);
    pitch_rate(k)=(-rho*df(3)+f(3)*drho)/(rho^2+f(3)^2);
    head_dir(k,:)=f.';
    head_w(k,:)=omega.';
end
yaw=unwrap(yaw);
yaw_error=rad2deg(yaw-yaw(1));
head_yaw=rad2deg(unwrap(head_yaw));
head_yaw_rate=rad2deg(head_yaw_rate);
pitch=rad2deg(pitch);
pitch_rate=rad2deg(pitch_rate);
q_head=rad2deg(a.q(:,1:4,3));
q_err=max(abs(q_head-q_head(1,:)),[],2);
xy=a.root(:,1:2)-a.root(1,1:2);
radius=hypot(xy(:,1),xy(:,2));
base_speed=hypot(a.base_v(:,1),a.base_v(:,2));
phase=[2.30,3.80,4.36,6.28,9.22,t(end)];
ix=@(s1,s2) find(t>=s1-1e-8 & t<=s2+1e-8);
hold=find(t>=phase(1)-1e-8 & t<phase(2)-1e-8);
kick=ix(phase(2),phase(3));
back=ix(phase(4),phase(6));
tail=ix(phase(6)-.5,phase(6));
landing=ix(5.1,phase(4));
k0=kick(1);
F=body_dir(k0,1:2);
F=F.'/norm(F);
right=squeeze(site(:,:,2));
rv=squeeze(site_v(:,:,2));
foot_forward=(right(:,1:2)-right(k0,1:2))*F;
foot_rate=rv(:,1:2)*F;
foot_3d=sqrt(sum(rv.^2,2));
head_delta=head_yaw-head_yaw(k0);
[~,j]=max(abs(head_delta(kick)));
turn_sign=sign(head_delta(kick(j)));
turn=turn_sign*head_delta;
lift=pitch(k0)-pitch;
support=a.contact(:,1)&~a.contact(:,2);
left=squeeze(site(:,:,1));
l0=left(hold(1),1:2);
hold_radius=hypot(xy(hold,1)-xy(hold(1),1),xy(hold,2)-xy(hold(1),2));
hold_left=hypot(left(hold,1)-l0(1),left(hold,2)-l0(2));
forward_half=half_time(t(kick),foot_forward(kick));
lift_half=half_time(t(kick),lift(kick));
turn_half=half_time(t(kick),turn(kick));
foot_rate_s=mean5(foot_rate);
lift_rate_s=mean5(-pitch_rate);
turn_rate_s=mean5(turn_sign*head_yaw_rate);
[peak_f,jf]=max(foot_rate_s(kick));
[peak_l,jl]=max(lift_rate_s(kick));
[peak_y,jy]=max(turn_rate_s(kick));
[deep,deep_idx]=max(pitch(landing));
foot_err=site-a.foot_ref;
v_err=site_v-a.foot_v_ref;
head_err=head_dir-a.head_dir_ref;
w_err=head_w-a.head_w_ref;
m=struct('hold_s',phase(2)-phase(1),'hold_left_pct',100*mean(support(hold)),...
    'hold_head_down_mean_deg',mean(pitch(hold)),'hold_head_pitch_p2p_deg',range_local(pitch(hold)),...
    'hold_base_drift_mm',1000*max(hold_radius),'hold_left_site_drift_mm',1000*max(hold_left),...
    'hold_right_min_clearance_mm',1000*min(a.sole_min_z(hold,2)),...
    'kick_left_pct',100*mean(support(kick)),'kick_right_forward_mm',1000*max(foot_forward(kick)),...
    'kick_right_peak_3d_mps',max(foot_3d(kick)),...
    'kick_right_peak_forward_25ms_mps',peak_f,'kick_right_peak_forward_time_s',t(kick(jf)),...
    'kick_head_lift_deg',max(lift(kick)),'kick_head_turn_rel_deg',max(turn(kick)),...
    'kick_head_joint_yaw_range_deg',range_local(q_head(kick,3)),...
    'kick_head_lift_peak_25ms_deg_s',peak_l,'kick_head_lift_peak_time_s',t(kick(jl)),...
    'kick_head_turn_peak_25ms_deg_s',peak_y,'kick_head_turn_peak_time_s',t(kick(jy)),...
    'foot_half_time_s',forward_half,'head_lift_half_time_s',lift_half,'head_turn_half_time_s',turn_half,...
    'head_lift_minus_foot_half_ms',1000*(lift_half-forward_half),...
    'head_turn_minus_foot_half_ms',1000*(turn_half-forward_half),...
    'landing_max_head_down_deg',deep,'landing_max_head_down_time_s',t(landing(deep_idx)),...
    'return_max_base_speed_mps',max(base_speed(back)),'end_xy_error_mm',1000*radius(end),...
    'end_body_yaw_error_deg',yaw_error(end),'end_head_pitch_error_deg',pitch(end)-pitch(1),...
    'end_head_joints_max_error_deg',q_err(end),'end_tail_base_rms_speed_mps',sqrt(mean(base_speed(tail).^2)),...
    'end_tail_double_pct',100*mean(all(a.contact(tail,:),2)),...
    'source_qpos_max_error',s.source_qpos_max_error,'source_qvel_max_error',s.source_qvel_max_error,...
    'fk_site_max_error_m',max(abs(foot_err(:))),'fk_velocity_max_error_mps',max(abs(v_err(:))),...
    'fk_head_dir_max_error',max(abs(head_err(:))),'fk_head_omega_max_error',max(abs(w_err(:))),...
    'nonfoot_frames',sum(a.nonfoot));
out=struct('a',a,'metrics',m,'phase',phase,'leg',leg,'feet',feet,'head',head,'beak',beak,...
    'head_dir',head_dir,'body_dir',body_dir,'pitch',pitch,'pitch_rate',pitch_rate,...
    'head_yaw',head_yaw,'head_yaw_rate',head_yaw_rate,'body_yaw_rate_deg_s',rad2deg(yaw_rate),...
    'yaw_error',yaw_error,'q_err',q_err,'radius',radius,'base_speed',base_speed,...
    'foot_forward',foot_forward,'foot_rate',foot_rate,'foot_3d',foot_3d,'lift',lift,'turn',turn,...
    'foot_rate_s',foot_rate_s,'lift_rate_s',lift_rate_s,'turn_rate_s',turn_rate_s,...
    'stage_time',s.stage_time,'stage_names',{s.stage_names});
end

function [angle,rate]=horizontal_angle(f,df)
angle=atan2(f(2),f(1));
rate=(f(1)*df(2)-f(2)*df(1))/(f(1)^2+f(2)^2);
end

function z=range_local(x)
z=max(x)-min(x);
end

function y=mean5(x)
b=ones(5,1);
y=conv(x,b,'same')./conv(ones(size(x)),b,'same');
end

function when=half_time(t,x)
half=.5*max(x);
k=find(x>=half,1);
if k==1
    when=t(1);
else
    when=t(k-1)+(t(k)-t(k-1))*(half-x(k-1))/(x(k)-x(k-1));
end
end

function show_metrics(profile,m)
fprintf('%s | hold %.2f s, left-only %.1f %%, head down %.2f deg\n',...
    profile,m.hold_s,m.hold_left_pct,m.hold_head_down_mean_deg);
fprintf('  Right foot %.1f mm; peak forward %.3f m/s; head turn %.1f deg, lift %.1f deg\n',...
    m.kick_right_forward_mm,m.kick_right_peak_forward_25ms_mps,m.kick_head_turn_rel_deg,m.kick_head_lift_deg);
fprintf('  Half-amplitude timing vs foot: turn %+.1f ms, lift %+.1f ms\n',...
    m.head_turn_minus_foot_half_ms,m.head_lift_minus_foot_half_ms);
fprintf('  Return XY %.1f mm, body yaw %+.2f deg, head joints %.2f deg max\n',...
    m.end_xy_error_mm,m.end_body_yaw_error_deg,m.end_head_joints_max_error_deg);
end

function write_samples(r,path)
f=fopen(path,'w');
cleanup=onCleanup(@() fclose(f)); %#ok<NASGU>
fprintf(f,['time_s,root_x_m,root_y_m,base_speed_mps,body_yaw_deg,body_yaw_rate_deg_s,'...
    'left_contact,right_contact,left_normal_force_n,right_normal_force_n,'...
    'right_sole_z_mm,right_foot_forward_mm,right_foot_forward_raw_mps,right_foot_forward_25ms_mps,'...
    'right_foot_speed_3d_mps,head_pitch_down_deg,head_pitch_rate_raw_deg_s,'...
    'head_yaw_relative_deg,head_yaw_rate_rel_raw_deg_s,head_lift_25ms_deg_s,'...
    'head_turn_25ms_deg_s,return_xy_error_mm,head_joints_max_error_deg\n']);
a=r.a;
m=[a.t,a.root(:,1:2),r.base_speed,r.yaw_error,r.body_yaw_rate_deg_s,...
    a.contact,a.normal_force_n,1000*a.sole_min_z(:,2),1000*r.foot_forward,r.foot_rate,r.foot_rate_s,...
    r.foot_3d,r.pitch,r.pitch_rate,r.head_yaw,r.head_yaw_rate,r.lift_rate_s,...
    r.turn_rate_s,1000*r.radius,r.q_err];
fprintf(f,[repmat('%.9g,',1,size(m,2)-1),'%.9g\n'],m.');
end

function compare_plots(r)
p=r.position; h=r.hd;
fig=figure('Name','V3 | baseline vs Feetech HD1910','Color','w','Position',[75 75 1190 720]);
ax=subplot(2,3,1,'Parent',fig);
pair(ax,p,h,p.pitch,h.pitch,'World head pitch','Nose-down (deg)',[1.8 4.8]);
ax=subplot(2,3,2,'Parent',fig);
pair(ax,p,h,p.foot_forward*1000,h.foot_forward*1000,'Right foot travel during kick','Forward from kick start (mm)',[3.72 4.54]);
ax=subplot(2,3,3,'Parent',fig);
pair(ax,p,h,p.foot_rate_s,h.foot_rate_s,'Right foot forward velocity','Velocity (m/s)',[3.72 4.54]);
ax=subplot(2,3,4,'Parent',fig);
pair(ax,p,h,p.turn_rate_s,h.turn_rate_s,'Head turn relative to torso','Yaw rate toward turn (deg/s)',[3.72 4.54]);
ax=subplot(2,3,5,'Parent',fig);
pair(ax,p,h,p.lift_rate_s,h.lift_rate_s,'Head lifting velocity','Pitch rate toward lift (deg/s)',[3.72 4.54]);
ax=subplot(2,3,6,'Parent',fig);
pair(ax,p,h,1000*p.radius,1000*h.radius,'Return to start','Base XY error (mm)',[6.28 10.6]);
end

function pair(ax,p,h,yp,yh,lab,unit,bounds)
hold(ax,'on');
plot(ax,p.a.t,yp,'Color',[.06 .45 .62],'LineWidth',1.5);
plot(ax,h.a.t,yh,'Color',[.80 .34 .18],'LineWidth',1.4);
xlim(ax,bounds);
grid(ax,'on');title(ax,lab);xlabel(ax,'Time (s)');ylabel(ax,unit);
legend(ax,{'Baseline','HD1910'},'Location','northeast');
end

function play_motion(r)
fig=figure('Name','V3 | synchronized mechanism playback','Color','w','Position',[105 115 1150 530]);
P={r.position,r.hd};
names={'Baseline position servo','HD1910 BAM M6'};
G=cell(2,7);
cap=cell(1,2);
blue=[.07 .48 .66]; red=[.85 .34 .16]; dark=[.12 .21 .34];
for side=1:2
    ax=subplot(1,2,side,'Parent',fig);
    hold(ax,'on');grid(ax,'on');axis(ax,'equal');view(ax,125,18);
    p=P{side}; path=p.a.root(:,1:2);
    plot3(ax,path(:,1),path(:,2),zeros(size(path,1),1),':','Color',[.55 .62 .72]);
    plot3(ax,0,0,0,'+','Color',dark,'MarkerSize',12,'LineWidth',1.4);
    for j=1:7
        color=dark;
        if any(j==[1 3]),color=blue;end
        if any(j==[2 4 6]),color=red;end
        G{side,j}=plot3(ax,nan,nan,nan,'-o','Color',color,'LineWidth',1.75,'MarkerSize',4,'MarkerFaceColor',color);
    end
    xlim(ax,[-.16 .21]);ylim(ax,[-.17 .16]);zlim(ax,[-.006 .29]);
    xlabel(ax,'X forward (m)');ylabel(ax,'Y left (m)');zlabel(ax,'Z up (m)');
    cap{side}=title(ax,names{side});
end
t=P{1}.a.t;
for k=1:8:numel(t)
    if ~ishandle(fig), return; end
    tick=tic;
    for side=1:2
        p=P{side};
        b=p.a.root(k,1:3).';
        for l=1:2
            e=p.feet(:,:,l,k);
            set_points(G{side,l},[b,p.leg(:,:,l,k),e(:,1)]);
            set_points(G{side,l+2},e(:,2:3));
            if p.a.contact(k,l), style='-'; else, style='--'; end
            set(G{side,l+2},'LineStyle',style);
        end
        hp=p.head(:,:,k);
        beak=p.beak(:,:,k);
        set_points(G{side,5},[b,hp(:,1:4),beak(:,1:2)]);
        set_points(G{side,6},beak(:,[4 3]));
        set_points(G{side,7},[b,b+.04*p.body_dir(k,:).']);
        feet=p.a.contact(k,:);
        set(cap{side},'String',{names{side},sprintf('%.2f s | L %d R %d | head %+.0f deg | foot %+.2f m/s',...
            t(k),feet(1),feet(2),p.pitch(k),p.foot_rate_s(k))});
    end
    drawnow;
    pause(max(0,.040-toc(tick)));
end
end

function set_points(h,p)
set(h,'XData',p(1,:),'YData',p(2,:),'ZData',p(3,:));
end

function R=quat_matrix(q)
q=q(:)/norm(q);
w=q(1);v=q(2:4);
X=[0 -v(3) v(2);v(3) 0 -v(1);-v(2) v(1) 0];
R=(w*w-v.'*v)*eye(3)+2*v*v.'+2*w*X;
end
