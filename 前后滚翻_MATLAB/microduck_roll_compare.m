function result = microduck_roll_compare(animate, makeFigures)
%MICRODUCK_ROLL_COMPARE Rebuild the rolling leg mechanisms and world velocities.
% microduck_roll_compare;                  % plots and mechanism playback
% r = microduck_roll_compare(false,false); % numeric results only
if nargin<1, animate=true; end
if nargin<2, makeFigures=true; end
here=fileparts(mfilename('fullpath'));
names={'forward_position','forward_hd','backward_position','backward_hd'};
for k=1:numel(names)
    name=names{k};
    s=load(fullfile(here,'data',[name,'.mat']));
    r=analyze(s);
    result.(name)=r;
    [peak,i]=max(r.smooth_speed(r.active,:),[],1);
    indices=find(r.active);
    fprintf('%s | turn %+.1f deg | 25 ms peak L/R %.3f / %.3f m/s at %.3f / %.3f s | FK errors %.2g m, %.2g m/s\n',...
        name,r.turn(end),peak(1),peak(2),r.a.t(indices(i(1))),r.a.t(indices(i(2))),r.fk_error_m,r.velocity_error_mps);
end
if makeFigures, plot_study(result,names); end
if animate, play_mechanism(result,names); end
end

function r=analyze(s)
a=s.data; g=s.geom; t=a.t; n=numel(t);
feet=zeros(3,3,2,n); legs=zeros(3,5,2,n); head=zeros(3,6,n);
foot_v=zeros(n,3,2); rot_v=zeros(n,3,2); joint_v=zeros(n,3,2);
reach=zeros(n,2);
for k=1:n
    R=quat_matrix(a.root(k,4:7));
    b=a.root(k,1:3).';
    v=a.base_v(k,:).';
    w=a.base_w(k,:).';
    for side=1:2
        [p,axis,e]=microduck_chain_fk(g.anchor0(:,:,side),g.axis0(:,:,side),g.foot0(:,:,side),a.q(k,:,side));
        legs(:,:,side,k)=R*p+b*ones(1,5);
        feet(:,:,side,k)=R*e+b*ones(1,3);
        J=zeros(3,5);
        for j=1:5
            J(:,j)=cross(axis(:,j),e(:,1)-p(:,j));
        end
        rotation=cross(w,R*e(:,1));
        joint=R*J*a.qd(k,:,side).';
        rot_v(k,:,side)=rotation.';
        joint_v(k,:,side)=joint.';
        foot_v(k,:,side)=(v+rotation+joint).';
        reach(k,side)=norm(e(:,1)-p(:,3));
    end
    [p,~,e]=microduck_chain_fk(g.anchor0(:,1:4,3),g.axis0(:,1:4,3),...
        [g.eye0(:),g.upper_tip0(:)],a.q(k,1:4,3));
    head(:,:,k)=R*[p,e]+b*ones(1,6);
end
start=s.phase_times_s(1);
turn=rad2deg(cumtrapz(t,a.pitch_rate_body_rad_s));
turn=turn-interp1(t,turn,start);
speed=reshape(sqrt(sum(foot_v.^2,2)),n,2);
win=ones(5,1);
weight=conv(ones(n,1),win,'same');
smooth_speed=[conv(speed(:,1),win,'same')./weight,conv(speed(:,2),win,'same')./weight];
pos=reshape(permute(feet(:,1,:,:),[4,1,3,2]),n,3,2);
error_p=pos-a.foot_ref;
error_v=foot_v-a.foot_v_ref;
r=struct('a',a,'label',strrep(strrep(s.label,'position','baseline'),'_',' '),'feet',feet,...
    'legs',legs,'head',head,'reach',reach,'foot_v',foot_v,'rot_v',rot_v,'joint_v',joint_v,...
    'speed',speed,'smooth_speed',smooth_speed,'turn',turn,'phase_times_s',s.phase_times_s,...
    'active',t>=start-1e-8&t<=s.analysis_end_s+1e-8,'fk_error_m',max(abs(error_p(:))),...
    'velocity_error_mps',max(abs(error_v(:))));
end

function plot_study(results,names)
f=figure('Name','MicroDuck roll | velocity, attitude and support','Color','w','Position',[65 60 1210 780]);
colors=[.03 .44 .62; .80 .31 .18];
for col=1:2
    a=results.(names{2*col-1}); b=results.(names{2*col});
    ax=subplot(3,2,col,'Parent',f); hold(ax,'on');
    for j=1:2
        plot(ax,a.a.t,a.smooth_speed(:,j),'-','Color',colors(j,:),'LineWidth',1.4);
    end
    for j=1:2
        plot(ax,b.a.t,b.smooth_speed(:,j),'--','Color',colors(j,:),'LineWidth',1.4);
    end
    format_axes(ax,[a.label(1:strfind(a.label,' ')-1),' roll | foot speed'], '25 ms speed (m/s)');
    legend(ax,{'Baseline L','Baseline R','HD1910 L','HD1910 R'},'Location','northeast');
    ax=subplot(3,2,col+2,'Parent',f); hold(ax,'on');
    plot(ax,a.a.t,a.turn,'Color',colors(1,:),'LineWidth',1.35);
    plot(ax,b.a.t,b.turn,'Color',colors(2,:),'LineWidth',1.35);
    format_axes(ax,'Integrated body pitch','Rotation (deg)');
    legend(ax,{'Baseline','HD1910'},'Location','southeast');
    ax=subplot(3,2,col+4,'Parent',f); hold(ax,'on');
    plot(ax,a.a.t,a.a.normal_force_n(:,3),'-','Color',colors(1,:),'LineWidth',1.25);
    plot(ax,a.a.t,a.a.normal_force_n(:,4),'-','Color',colors(2,:),'LineWidth',1.25);
    plot(ax,b.a.t,b.a.normal_force_n(:,3),'--','Color',colors(1,:),'LineWidth',1.25);
    plot(ax,b.a.t,b.a.normal_force_n(:,4),'--','Color',colors(2,:),'LineWidth',1.25);
    format_axes(ax,'Ground load transfer','Normal force (N)');
    legend(ax,{'Baseline head','Baseline trunk','HD1910 head','HD1910 trunk'},'Location','northeast');
end
end

function format_axes(ax,label,units)
title(ax,label); ylabel(ax,units); xlabel(ax,'Time from clip start (s)'); grid(ax,'on');
end

function play_mechanism(results,names)
f=figure('Name','MicroDuck roll | mechanism playback','Color','w','Position',[65 55 1160 730]);
g=cell(4,7); cap=cell(4,1); p=cell(4,1);
colors=[.03 .44 .62; .80 .31 .18; .03 .44 .62; .80 .31 .18; .11 .19 .30; .32 .57 .24; .43 .35 .64];
for k=1:4
    p{k}=results.(names{k});
    ax=subplot(2,2,k,'Parent',f); hold(ax,'on'); grid(ax,'on'); axis(ax,'equal');
    x=p{k}.a.root(:,1);
    xlim(ax,[min(x)-.23,max(x)+.23]); ylim(ax,[-.015,.31]);
    plot(ax,[min(x)-.24,max(x)+.24],[0,0],':','Color',[.60 .64 .68]);
    for j=1:7
        g{k,j}=plot(ax,nan,nan,'-o','Color',colors(j,:),'LineWidth',1.6,'MarkerSize',4);
    end
    set(g{k,6},'Marker','d','MarkerFaceColor',colors(6,:));
    set(g{k,7},'LineStyle',':','Marker','none');
    xlabel(ax,'World X (m)'); ylabel(ax,'World Z (m)'); cap{k}=title(ax,p{k}.label);
end
last=max(cellfun(@(m)numel(m.a.t),p));
for frame=1:8:last
    if ~ishandle(f), return; end
    tick=tic;
    for k=1:4
        d=p{k}; i=min(frame,numel(d.a.t)); b=d.a.root(i,1:3).';
        for side=1:2
            e=d.feet(:,:,side,i);
            place(g{k,side},[b,d.legs(:,:,side,i),e(:,1)]);
            place(g{k,side+2},e(:,2:3));
            if d.a.contact(i,side), style='-'; else, style='--'; end
            set(g{k,side+2},'LineStyle',style);
        end
        place(g{k,5},[b,d.head(:,:,i)]);
        place(g{k,6},d.a.center_of_mass_m(i,:).');
        place(g{k,7},[b,b+.06*d.a.torso_forward(i,:).']);
        set(cap{k},'String',{d.label,sprintf('%.2f s | body %+.0f deg | foot speed L %.2f R %.2f m/s',...
            d.a.t(i),d.turn(i),d.smooth_speed(i,1),d.smooth_speed(i,2))});
    end
    drawnow;
    pause(max(0,.04-toc(tick)));
end
end

function place(h,p)
set(h,'XData',p(1,:),'YData',p(3,:));
end

function R=quat_matrix(q)
q=q(:)/norm(q);
w=q(1); v=q(2:4);
X=[0 -v(3) v(2); v(3) 0 -v(1); -v(2) v(1) 0];
R=(w*w-v.'*v)*eye(3)+2*v*v.'+2*w*X;
end
