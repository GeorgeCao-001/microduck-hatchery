function result = microduck_leg_demo(mode, animate, makeFigures)
%MICRODUCK_LEG_DEMO Show the MicroDuck's forward and backward leg motion.
% microduck_leg_demo
% microduck_leg_demo('forward', false)
% r = microduck_leg_demo('both', false, false); % numerical analysis only
% Data were integrated by MuJoCo; MATLAB recomputes rigid FK and velocity.
if nargin < 1, mode = 'both'; end
if nargin < 2, animate = true; end
if nargin < 3, makeFigures = true; end
mode = validatestring(mode, {'both','forward','backward'});
folder = fileparts(mfilename('fullpath'));
names = {'forward','backward'};
if ~strcmp(mode,'both'), names = {mode}; end
for n = 1:numel(names)
    rec = load(fullfile(folder,'data',[names{n},'.mat']));
    result.(names{n}) = analyze(rec, names{n});
end
if makeFigures
    mechanism_figure(rec.geom);
    comparison_figures(result, names);
    if animate
        gait_animation(result, names);
    end
end
end

function out = analyze(rec, name)
a = rec.run;
g = rec.geom;
t = a.t(:);
N = numel(t);
pos = zeros(N,3,2);
vel = zeros(N,3,2);
rel = zeros(N,3,2);
Jx = zeros(N,5,2);
point = zeros(3,5,2,N);
sole = zeros(3,2,2,N);
for k = 1:N
    R = quat_matrix(a.root(k,4:7));
    r = a.root(k,1:3).';
    for side = 1:2
        [p,f,J] = microduck_leg_fk(g,a.q(k,:,side),side);
        point(:,:,side,k) = R*p + r*ones(1,5);
        sole(:,:,side,k) = R*f(:,2:3) + r*ones(1,2);
        arm = R*f(:,1);
        rel(k,:,side) = arm.';
        pos(k,:,side) = (r + arm).';
        Jw = R*J;
        Jx(k,:,side) = Jw(1,:);
        vel(k,:,side) = (a.base_vel(k,:).' + cross(a.base_omega(k,:).',arm) + Jw*a.qd(k,:,side).').';
    end
end
fd = zeros(size(pos));
for side = 1:2
    for d = 1:3
        fd(:,d,side) = gradient(pos(:,d,side),t);
    end
end
errorPosition = sqrt(sum((pos-a.site_ref).^2,2));
errorJacobian = sqrt(sum((vel-a.site_v_ref).^2,2));
errorSampled = sqrt(sum((fd-vel).^2,2));
window = find(t >= rec.measure_s(1) & t <= rec.measure_s(2));
edges = [window(1),window(end)];
baseV = (a.root(edges(2),1)-a.root(edges(1),1))/diff(t(edges));
contact = a.grf_z_N > .20;
strike = cell(1,2);
strideX = [];
strideT = [];
for side = 1:2
    raw = contact(:,side);
    chatter = find(raw(1:end-2) == raw(3:end) & raw(2:end-1) ~= raw(1:end-2))+1;
    contact(chatter,side) = raw(chatter-1);
    landing = find(diff(contact(:,side)) == 1)+1;
    landing = landing(landing >= edges(1) & landing <= edges(2));
    keep = zeros(size(landing));
    n = 0;
    for k = reshape(landing,1,[])
        if n == 0 || t(k)-t(keep(n)) > .18
            n = n + 1;
            keep(n) = k;
        end
    end
    keep = keep(1:n);
    strike{side} = keep;
    strideX = [strideX; diff(pos(keep,1,side))]; %#ok<AGROW>
    strideT = [strideT; diff(t(keep))]; %#ok<AGROW>
end
qMid = a.q(window,:,:);
margin = min(qMid-reshape(g.joint_min,1,5,2),reshape(g.joint_max,1,5,2)-qMid);
fdWindow = errorSampled(window,:,:);
out = struct('name',name,'run',a,'geom',g,'sample_hz',rec.sample_hz,...
    'window',window,'contact',contact,'strikes',{strike},'joint_world_m',point,...
    'sole_segment_world_m',sole,'foot_world_m',pos,'foot_relative_m',rel,...
    'foot_world_mps',vel,'foot_fd_mps',fd,'foot_Jx_m_rad',Jx,...
    'v_mean_mps',baseV,'v_stride_mps',mean(strideX)/mean(strideT),...
    'stride_m',mean(strideX),'stride_s',mean(strideT),'steps_per_s',2/mean(strideT),...
    'duty',mean(contact(window,:),1),'peak_foot_clearance_m',max(a.sole_min_z_m(window,:),[],1),...
    'max_torque_nm',squeeze(max(abs(a.leg_torque_nm(window,:,:)),[],1)),...
    'max_omega_rad_s',squeeze(max(abs(a.qd(window,:,:)),[],1)),...
    'min_joint_margin_rad',min(margin(:)),...
    'fk_error_m',max(errorPosition(:)),'velocity_error_mps',max(errorJacobian(:)),...
    'fd_rms_mps',sqrt(mean(fdWindow(:).^2)));
fprintf('%s | X speed %+.4f m/s | stride %+.1f mm / %.3f s | stride method %+.4f m/s\n',...
    name,baseV,1000*out.stride_m,out.stride_s,out.v_stride_mps);
fprintf('  FK max %.3g m | Jacobian velocity max %.3g m/s | 50 Hz FD RMS %.4f m/s\n',...
    out.fk_error_m,out.velocity_error_mps,out.fd_rms_mps);
end

function mechanism_figure(g)
colors = [0.06 .47 .62;.85 .33 .16];
fig = figure('Name','MicroDuck | 5R leg geometry','Color','w','Position',[65 90 1180 520]);
ax = subplot(1,2,1,'Parent',fig);
hold(ax,'on');
for side = 1:2
    p = g.anchors0(:,:,side)*1000;
    e = g.foot_points0(:,:,side)*1000;
    c = colors(side,:);
    chain = [zeros(3,1),p,e(:,1)];
    plot3(ax,chain(1,:),chain(2,:),chain(3,:),'-o','Color',c,'LineWidth',2,'MarkerFaceColor',c);
    plot3(ax,e(1,2:3),e(2,2:3),e(3,2:3),'-','Color',c,'LineWidth',5);
    u = g.axes0(:,:,side);
    quiver3(ax,p(1,:),p(2,:),p(3,:),u(1,:)*14,u(2,:)*14,u(3,:)*14,0,'Color',c,'LineWidth',1);
end
grid(ax,'on'); axis(ax,'equal'); view(ax,39,21);
xlabel(ax,'X forward (mm)'); ylabel(ax,'Y left (mm)'); zlabel(ax,'Z up (mm)');
title(ax,'Zero-angle geometry and positive hinge axes');

ax = subplot(1,2,2,'Parent',fig);
hold(ax,'on'); grid(ax,'on'); axis(ax,'equal');
p = g.anchors0(:,:,1)*1000; e = g.foot_points0(:,:,1)*1000;
chain = [zeros(3,1),p,e(:,1)];
plot(ax,chain(1,:),chain(3,:),'-o','Color',colors(1,:),'LineWidth',2,'MarkerFaceColor',colors(1,:));
plot(ax,e(1,2:3),e(3,2:3),'-','Color',[0.15 .18 .24],'LineWidth',5);
labels = {'1  Hip yaw','2  Hip roll','3  Hip pitch','4  Knee','5  Ankle'};
shift = [6 5;5 -1;-20 7;-34 1;-33 1];
for k = 1:5
    text(ax,p(1,k)+shift(k,1),p(3,k)+shift(k,2),labels{k},'FontSize',10);
end
for k = 3:4
    mid = (p(:,k)+p(:,k+1))/2;
    len = norm(p([1 3],k+1)-p([1 3],k));
    text(ax,mid(1)+6,mid(3)-6,sprintf('%.1f mm',len),'Color',colors(1,:),'FontWeight','bold');
end
text(ax,e(1,1)+4,e(3,1)+6,'Foot site');
xlim(ax,[-75 63]); ylim(ax,[-115 10]);
xlabel(ax,'X (mm)'); ylabel(ax,'Z (mm)'); title(ax,'Left leg sagittal projection');
end

function comparison_figures(result, names)
fig = figure('Name','MicroDuck | gait and velocity','Color','w','Position',[85 95 1220 355*numel(names)]);
loadFig = figure('Name','MicroDuck | contact and actuator load','Color','w','Position',[115 100 1220 355*numel(names)]);
colors = [0.06 .47 .62;.85 .33 .16];
for n = 1:numel(names)
    out = result.(names{n});
    a = out.run;
    t = a.t;
    w = out.window;
    cap = [upper(names{n}(1)), names{n}(2:end)];
    ax = subplot(numel(names),3,3*n-2,'Parent',fig); hold(ax,'on');
    plot(ax,t,a.base_vel(:,1),'Color',colors(1,:),'LineWidth',1.5);
    plot(ax,t,a.cmd_vx_body,'--','Color',[.55 .59 .65]);
    plot(ax,t(w([1 end])),out.v_mean_mps*[1 1],'-.','Color',colors(2,:),'LineWidth',1.1);
    ylabel(ax,'Velocity (m/s)'); xlabel(ax,'Time (s)'); grid(ax,'on'); title(ax,[cap ' | body X velocity']);
    legend(ax,{'World velocity','Body command','Window mean'},'Location','best');

    ax = subplot(numel(names),3,3*n-1,'Parent',fig); hold(ax,'on');
    for s = 1:2
        strike = out.strikes{s};
        xx = 1000*out.foot_relative_m(:,1,s);
        zz = 1000*max(0,a.sole_min_z_m(:,s));
        plot(ax,xx(w),zz(w),'Color',colors(s,:),'LineWidth',1.2);
        plot(ax,xx(strike),zz(strike),'o','Color',colors(s,:),'MarkerFaceColor',colors(s,:),'HandleVisibility','off');
    end
    xlabel(ax,'Foot site X relative to trunk (mm)'); ylabel(ax,'Sole clearance (mm)');
    grid(ax,'on'); title(ax,[cap ' | foot swing loop']); legend(ax,{'Left','Right'},'Location','best');

    ax = subplot(numel(names),3,3*n,'Parent',fig); hold(ax,'on');
    i = w(t(w) <= t(w(1))+1.2);
    plot(ax,t(i),out.foot_world_mps(i,1,1),'Color',colors(1,:),'LineWidth',1.5);
    plot(ax,t(i),out.foot_fd_mps(i,1,1),':','Color',[.2 .22 .26],'LineWidth',1.2);
    plot(ax,t(i),a.base_vel(i,1),'--','Color',colors(2,:));
    grid(ax,'on'); xlabel(ax,'Time (s)'); ylabel(ax,'Velocity (m/s)'); title(ax,[cap ' | left foot and base']);
    legend(ax,{'Jacobian','50 Hz difference','Base'},'Location','best');

    ax = subplot(numel(names),3,3*n-2,'Parent',loadFig);
    plot(ax,t(i),a.grf_z_N(i,:),'LineWidth',1.25); grid(ax,'on');
    xlabel(ax,'Time (s)'); ylabel(ax,'Normal load (N)');
    title(ax,[cap ' | alternating contact']); legend(ax,{'Left','Right'},'Location','best');
    ax = subplot(numel(names),3,3*n-1,'Parent',loadFig);
    plot(ax,t(i),a.leg_torque_nm(i,3:5,1),'LineWidth',1.25); grid(ax,'on');
    xlabel(ax,'Time (s)'); ylabel(ax,'Torque (N m)');
    title(ax,[cap ' | left sagittal drive']); legend(ax,{'Hip pitch','Knee','Ankle'},'Location','best');
    ax = subplot(numel(names),3,3*n,'Parent',loadFig);
    bar(ax,out.max_torque_nm); grid(ax,'on'); ylabel(ax,'Peak absolute torque (N m)');
    set(ax,'XTick',1:5,'XTickLabel',{'Yaw','Roll','Hip','Knee','Ankle'});
    title(ax,[cap ' | peak sampled drive torque']); legend(ax,{'Left','Right'},'Location','best');
end
end

function gait_animation(result, names)
fig = figure('Name','MicroDuck | synchronized leg animation','Color','w','Position',[100 110 1070 485]);
colors = [0.06 .47 .62;.85 .33 .16];
leg = cell(numel(names),2); sole = leg; base = cell(size(names));
txt = cell(size(names));
for n = 1:numel(names)
    ax = subplot(1,numel(names),n,'Parent',fig);
    hold(ax,'on'); grid(ax,'on'); axis(ax,'equal');
    plot(ax,[-.18 .18],[0 0],'-','Color',[.32 .36 .44]);
    xlim(ax,[-.155 .155]); ylim(ax,[-.009 .175]);
    xlabel(ax,'X relative to trunk (m)'); ylabel(ax,'Z above ground (m)');
    signX = 1; if strcmp(names{n},'backward'), signX = -1; end
    quiver(ax,0,.150,.063*signX,0,0,'Color',[.1 .15 .18],'LineWidth',1.7);
    base{n} = plot(ax,nan,nan,'-','Color',[.12 .17 .24],'LineWidth',7);
    for s = [2 1]
        leg{n,s} = plot(ax,nan,nan,'-o','Color',colors(s,:),'LineWidth',1.8,'MarkerFaceColor',colors(s,:));
        sole{n,s} = plot(ax,nan,nan,'-','Color',colors(s,:),'LineWidth',4.2);
    end
    txt{n} = title(ax,names{n});
end
stride = 2;
ref = result.(names{1});
N = numel(ref.run.t);
for k = 1:stride:N
    if ~ishandle(fig), return; end
    tic;
    for n = 1:numel(names)
        out = result.(names{n});
        a = out.run;
        root = a.root(k,1:3).';
        R = quat_matrix(a.root(k,4:7));
        rb = root + R*[-.025 .035; 0 0; 0 0];
        set(base{n},'XData',rb(1,:)-root(1),'YData',rb(3,:));
        for s = 1:2
            p = [root,out.joint_world_m(:,:,s,k),out.foot_world_m(k,:,s).'];
            e = out.sole_segment_world_m(:,:,s,k);
            set(leg{n,s},'XData',p(1,:)-root(1),'YData',p(3,:));
            style = '--'; if out.contact(k,s), style = '-'; end
            set(sole{n,s},'XData',e(1,:)-root(1),'YData',e(3,:),'LineStyle',style);
        end
        set(txt{n},'String',sprintf('%s | %.2f s | X %+.2f m | v_X %+.2f m/s',...
            names{n},a.t(k),root(1),a.base_vel(k,1)));
    end
    drawnow;
    pause(max(0,stride/ref.sample_hz-toc));
end
end

function R = quat_matrix(q)
q = q(:)/norm(q);
w = q(1); v = q(2:4);
V = [0 -v(3) v(2); v(3) 0 -v(1); -v(2) v(1) 0];
R = (w*w-v.'*v)*eye(3) + 2*(v*v.') + 2*w*V;
end
