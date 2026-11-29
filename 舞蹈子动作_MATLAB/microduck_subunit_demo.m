function results = microduck_subunit_demo(mode, animate, figures, exportFolder)
%MICRODUCK_SUBUNIT_DEMO Rebuild and compare four V2 subunits.
% microduck_subunit_demo
% microduck_subunit_demo('kick_left',true)
% r = microduck_subunit_demo('all',false,false,'data')
% MATLAB base functions are sufficient. The MAT files contain MuJoCo replay data.
keys = {'flash_left','pivot_360','kick_left','bow_lift'};
labels = {'Diagonal flash','Full pivot','Left air kick','Laugh bow and lift'};
if nargin<1, mode='all'; end
if nargin<2, animate=true; end
if nargin<3, figures=true; end
if nargin<4, exportFolder=''; end
mode = validatestring(mode,[{'all'},keys]);
idx = 1:4;
if ~strcmp(mode,'all'), idx = find(strcmp(mode,keys)); end
base = fileparts(mfilename('fullpath'));
for i = idx
    s = load(fullfile(base,'data',[keys{i},'.mat']));
    r = rebuild(s,keys{i},labels{i});
    results.(keys{i}) = r;
    print_summary(r);
    if ~isempty(exportFolder)
        if ~exist(exportFolder,'dir'), mkdir(exportFolder); end
        write_series(r,fullfile(exportFolder,[keys{i},'_200hz.csv']));
    end
end
if figures
    draw_overview(results,keys(idx));
    if animate
        play_units(results,keys(idx));
    end
end
end

function r = rebuild(s,key,label)
a = s.data;
g = s.geom;
t = a.t(:);
N = numel(t);
head_origin = zeros(3,5,N);
leg_origin = zeros(3,5,2,N);
foot = zeros(3,3,2,N);
foot_v = zeros(3,2,N);
beak = zeros(3,4,N);
beak_v = zeros(N,3);
head_w = zeros(N,3);
head_dir = zeros(N,3);
head_pitch = zeros(N,1);
head_pitch_rate = zeros(N,1);
base_fwd = zeros(N,3);
yaw_rate = zeros(N,1);
for k = 1:N
    R = quat_matrix(a.root(k,4:7));
    root = a.root(k,1:3).';
    v = a.v_base(k,:).';
    w = a.w_base(k,:).';
    f = R(:,1);
    df = cross(w,f);
    base_fwd(k,:) = f.';
    yaw_rate(k) = (f(1)*df(2)-f(2)*df(1))/(f(1)^2+f(2)^2);
    for side = 1:2
        [p,u,e] = microduck_chain_fk(g.anchor0(:,:,side),g.axis0(:,:,side),g.foot0(:,:,side),a.q(k,:,side));
        leg_origin(:,:,side,k) = R*p+root*ones(1,5);
        foot(:,:,side,k) = R*e+root*ones(1,3);
        foot_v(:,side,k) = point_velocity(R,v,w,p,u,e(:,1),a.qd(k,:,side).');
    end
    H = [g.eye0(:),g.upper_tip0(:)];
    [~,U4,E4,R4] = microduck_chain_fk(g.anchor0(:,:,3),g.axis0(:,:,3),H,a.q(k,1:4,3));
    [p,u,E5] = microduck_chain_fk(g.anchor0(:,:,3),g.axis0(:,:,3),g.lower_tip0(:),a.q(k,:,3));
    head_origin(:,:,k) = R*p+root*ones(1,5);
    beak(:,:,k) = R*[E4,E5,p(:,5)]+root*ones(1,4); % eye, upper tip, lower tip, hinge
    beak_v(k,:) = point_velocity(R,v,w,p,u,E5,a.qd(k,:,3).').';
    oh = w+R*U4*a.qd(k,1:4,3).';
    dh = R*R4*g.head_direction0(:);
    ddh = cross(oh,dh);
    rho = hypot(dh(1),dh(2));
    rho_dot = (dh(1)*ddh(1)+dh(2)*ddh(2))/rho;
    head_pitch(k) = atan2(-dh(3),rho);
    head_pitch_rate(k) = (-rho*ddh(3)+dh(3)*rho_dot)/(rho^2+dh(3)^2);
    head_dir(k,:) = dh.';
    head_w(k,:) = oh.';
end
site = permute(reshape(foot(:,1,:,:),3,2,N),[3 1 2]);
site_v = permute(foot_v,[3 1 2]);
lower = reshape(beak(:,3,:),3,N).';
upper = reshape(beak(:,2,:),3,N).';
qjaw = a.q(:,5,3);
w_jaw = a.qd(:,5,3);
window = ones(5,1);
w_jaw_25ms = conv(w_jaw,window,'same')./conv(ones(N,1),window,'same');
yaw = unwrap(atan2(base_fwd(:,2),base_fwd(:,1)));
yaw = yaw-yaw(1);
root_dx = a.root(:,1:2)-a.root(1,1:2);
net = norm(root_dx(end,:));
speed = hypot(a.v_base(:,1),a.v_base(:,2));
site_fd = zeros(size(site_v));
for side = 1:2
    for n=1:3
        site_fd(:,n,side)=gradient(site(:,n,side),t);
    end
end
fd = reshape(sqrt(sum((site_fd-site_v).^2,2)),N,2);
fd_valid = fd(2:end-1,:);
foot_err=site-a.foot_ref;
foot_v_err=site_v-a.foot_v_ref;
beak_err=lower-a.beak_lower_ref;
upper_err=upper-a.beak_upper_ref;
beak_v_err=beak_v-a.beak_lower_v_ref;
head_dir_err=head_dir-a.head_dir_ref;
head_w_err=head_w-a.head_w_ref;
[~,kz] = max(site(:,3,1));
k0 = find(a.contact(1:kz,1),1,'last');
k1 = kz-1+find(a.contact(kz:end,1),1,'first');
swing = k0+1:k1-1;
q6 = squeeze(site_v(:,1:2,1));
lf_speed_xy = hypot(q6(:,1),q6(:,2));
lf_speed_3d = sqrt(sum(site_v(:,:,1).^2,2));
common = struct('duration_s',t(end)-t(1),'net_xy_m',net,'arc_xy_m',trapz(t,speed),...
    'mean_chord_mps',net/(t(end)-t(1)),'max_xy_mps',max(speed),'max_radius_m',max(hypot(root_dx(:,1),root_dx(:,2))),...
    'sole_max_height_m',max(a.sole_min_z,[],1),'final_contact',a.contact(end,:),...
    'double_support_fraction',mean(all(a.contact,2)),...
    'yaw_delta_deg',rad2deg(yaw(end)),'yaw_mean_deg_s',rad2deg(yaw(end))/(t(end)-t(1)),...
    'yaw_max_deg_s',rad2deg(max(abs(yaw_rate))),...
    'yaw_integral_delta_deg',rad2deg(trapz(t,yaw_rate)-yaw(end)),...
    'head_pitch_deg',rad2deg([min(head_pitch),max(head_pitch)]),...
    'head_rate_deg_s',rad2deg([min(head_pitch_rate),max(head_pitch_rate)]),...
    'jaw_max_deg',rad2deg(max(qjaw)),'jaw_rate_peak_deg_s',rad2deg(max(abs(w_jaw))),...
    'jaw_rate_25ms_peak_deg_s',rad2deg(max(abs(w_jaw_25ms))),...
    'beak_tip_speed_mps',max(sqrt(sum(beak_v.^2,2))),...
    'fk_foot_m',max(abs(foot_err(:))),'fk_beak_m',max([abs(beak_err(:));abs(upper_err(:))]),...
    'fk_foot_v_mps',max(abs(foot_v_err(:))),'fk_beak_v_mps',max(abs(beak_v_err(:))),...
    'head_dir_error',max(abs(head_dir_err(:))),'head_omega_error_rad_s',max(abs(head_w_err(:))),...
    'foot_fd_rms_mps',sqrt(mean(fd_valid(:).^2)));
if strcmp(key,'kick_left') && ~isempty(swing)
    sxy = site(swing,1:2,1)-site(k0,1:2,1);
    common.kick_liftoff_s = t(swing(1));
    common.kick_landing_s = t(k1);
    common.kick_air_s = t(k1)-t(swing(1));
    common.kick_lift_m = site(kz,3,1)-site(k0,3,1);
    common.kick_peak_sole_clear_m = max(a.sole_min_z(swing,1));
    common.kick_peak_excursion_xy_m = max(hypot(sxy(:,1),sxy(:,2)));
    common.kick_peak_xy_mps = max(lf_speed_xy(swing));
    common.kick_peak_3d_mps = max(lf_speed_3d(swing));
    common.kick_right_support_fraction = mean(a.contact(swing,2));
    common.kick_left_interval = [swing(1),k1];
end
r = struct('key',key,'label',label,'source_clip',s.source_clip,'a',a,'metrics',common,...
    'leg_origin',leg_origin,'foot',foot,'foot_v',site_v,'head_origin',head_origin,'beak',beak,...
    'beak_v',beak_v,'head_dir',head_dir,'head_pitch',head_pitch,'head_pitch_rate',head_pitch_rate,...
    'qjaw',qjaw,'w_jaw',w_jaw,'w_jaw_25ms',w_jaw_25ms,'base_fwd',base_fwd,...
    'base_speed',speed,'yaw',yaw,'yaw_rate',yaw_rate,'left_foot_speed',lf_speed_3d);
end

function velocity = point_velocity(R,v,w,anchor,axis_now,point,qd)
J = zeros(3,numel(qd));
for j = 1:numel(qd)
    J(:,j) = cross(axis_now(:,j),point-anchor(:,j));
end
velocity = v+cross(w,R*point)+R*J*qd;
end

function print_summary(r)
m = r.metrics;
fprintf('%s | %.2f s (%s %.2f to %.2f s)\n',r.key,m.duration_s,r.source_clip,r.a.source_time(1),r.a.source_time(end));
fprintf('  Base chord %.4f m, mean %.3f m/s, peak %.3f m/s | yaw %.2f deg, mean %.2f deg/s, peak %.2f deg/s\n',...
    m.net_xy_m,m.mean_chord_mps,m.max_xy_mps,m.yaw_delta_deg,m.yaw_mean_deg_s,m.yaw_max_deg_s);
if strcmp(r.key,'kick_left')
    fprintf('  Kick %.3f s airborne, sole peak %.1f mm, peak 3D speed %.3f m/s\n',...
        m.kick_air_s,1000*m.kick_peak_sole_clear_m,m.kick_peak_3d_mps);
end
if strcmp(r.key,'bow_lift')
    fprintf('  Head pitch %.1f to %.1f deg, pitch rate %.1f to %.1f deg/s\n',...
        m.head_pitch_deg,m.head_rate_deg_s);
    fprintf('  Jaw %.1f deg max, %.1f deg/s raw peak, %.1f deg/s 25 ms mean peak\n',...
        m.jaw_max_deg,m.jaw_rate_peak_deg_s,m.jaw_rate_25ms_peak_deg_s);
end
fprintf('  Max component errors across FK: foot %.2e m, beak %.2e m, velocity %.2e m/s\n\n',...
    m.fk_foot_m,m.fk_beak_m,max(m.fk_foot_v_mps,m.fk_beak_v_mps));
end

function write_series(r,file)
a = r.a;
id = fopen(file,'w');
clean = onCleanup(@() fclose(id)); %#ok<NASGU>
fprintf(id,['clip_time_s,source_time_s,base_x_m,base_y_m,base_z_m,base_vx_mps,base_vy_mps,base_vz_mps,' ...
    'base_planar_speed_mps,yaw_rel_deg,yaw_rate_deg_s,left_contact,right_contact,' ...
    'left_sole_clearance_mm,right_sole_clearance_mm,left_foot_vx_mps,left_foot_vy_mps,left_foot_vz_mps,'...
    'right_foot_vx_mps,right_foot_vy_mps,right_foot_vz_mps,left_foot_speed_mps,'...
    'head_nose_down_deg,head_pitch_rate_deg_s,jaw_deg,jaw_rate_deg_s,jaw_25ms_deg_s,beak_tip_speed_mps\n']);
values = [a.t,a.source_time,a.root(:,1:3),a.v_base,r.base_speed,rad2deg(r.yaw),rad2deg(r.yaw_rate),...
    a.contact,max(0,a.sole_min_z)*1000,r.foot_v(:,:,1),r.foot_v(:,:,2),r.left_foot_speed,...
    rad2deg(r.head_pitch),rad2deg(r.head_pitch_rate),rad2deg(r.qjaw),rad2deg(r.w_jaw),...
    rad2deg(r.w_jaw_25ms),sqrt(sum(r.beak_v.^2,2))];
fmt = [repmat('%.9g,',1,size(values,2)-1),'%.9g\n'];
fprintf(id,fmt,values.');
end

function draw_overview(result,keys)
fig = figure('Name','MicroDuck | subunit kinematics','Color','w','Position',[80 80 1120 750]);
for k = 1:numel(keys)
    r = result.(keys{k});
    t = r.a.t;
    ax = subplot(numel(keys),2,2*k-1,'Parent',fig); hold(ax,'on');
    switch r.key
        case 'flash_left'
            plot(ax,r.a.root(:,1)*100,r.a.root(:,2)*100,'LineWidth',1.5);
            axis(ax,'equal'); xlabel(ax,'X (cm)'); ylabel(ax,'Y (cm)'); title(ax,'Base translation');
        case 'pivot_360'
            plot(ax,t,rad2deg(r.yaw),'LineWidth',1.5);
            xlabel(ax,'Time (s)'); ylabel(ax,'Yaw (deg)'); title(ax,'Continuous yaw');
        case 'kick_left'
            plot(ax,t,1000*r.a.sole_min_z,'LineWidth',1.2);
            xlabel(ax,'Time (s)'); ylabel(ax,'Sole lowest point (mm)'); title(ax,'Kick and support heights');
            legend(ax,{'Left','Right'},'Location','northeast');
        case 'bow_lift'
            plot(ax,t,rad2deg([r.head_pitch,r.qjaw]),'LineWidth',1.2);
            xlabel(ax,'Time (s)'); ylabel(ax,'Angle (deg)'); title(ax,'Head pitch and jaw');
            legend(ax,{'Nose-down','Jaw'},'Location','northeast');
    end
    grid(ax,'on');
    ax = subplot(numel(keys),2,2*k,'Parent',fig); hold(ax,'on');
    switch r.key
        case 'flash_left'
            plot(ax,t,[r.a.v_base(:,1:2),r.base_speed],'LineWidth',1.2);
            ylabel(ax,'Speed (m/s)'); legend(ax,{'v_X','v_Y','XY norm'},'Location','northeast');
        case 'pivot_360'
            plot(ax,t,rad2deg(r.yaw_rate),'LineWidth',1.3); ylabel(ax,'Yaw rate (deg/s)');
        case 'kick_left'
            plot(ax,t,r.left_foot_speed,'LineWidth',1.3); ylabel(ax,'3D speed (m/s)');
        case 'bow_lift'
            plot(ax,t,rad2deg([r.head_pitch_rate,r.w_jaw,r.w_jaw_25ms]),'LineWidth',1.2);
            ylabel(ax,'Rate (deg/s)'); legend(ax,{'Head pitch','Jaw raw','Jaw 25 ms'},'Location','northeast');
    end
    xlabel(ax,'Time (s)'); title(ax,[r.label,' velocity']); grid(ax,'on');
end
end

function play_units(result,keys)
fig = figure('Name','MicroDuck | mechanism animation','Color','w','Position',[135 90 1100 610]);
color = [.08 .51 .66;.84 .33 .16];
for k = 1:numel(keys)
    if ~ishandle(fig), return; end
    r = result.(keys{k});
    t = r.a.t;
    ax = subplot(ceil(numel(keys)/2),min(2,numel(keys)),k,'Parent',fig);
    hold(ax,'on'); grid(ax,'on'); axis(ax,'equal');
    istop = strcmp(r.key,'flash_left') || strcmp(r.key,'pivot_360');
    ishead = strcmp(r.key,'bow_lift');
    cols = [1,3]; yname='Z (m)';
    if istop, cols=[1,2]; yname='Y (m)'; end
    shift = r.a.root(1,1:3).';
    shift(3) = 0;
    if istop
        root = r.a.root(:,1:2)-shift(1:2).';
        plot(ax,root(:,1),root(:,2),':','Color',[.35 .43 .54],'LineWidth',1.2);
        xlim(ax,[min(root(:,1))-.14,max(root(:,1))+.14]);
        ylim(ax,[min(root(:,2))-.13,max(root(:,2))+.13]);
    elseif ishead
        xlim(ax,[-.105 .15]); ylim(ax,[.075 .28]);
    else
        xlim(ax,[-.105 .135]); ylim(ax,[-.006 .18]);
        plot(ax,[-.12 .15],[0 0],'-','Color',[.4 .45 .52]);
    end
    xlabel(ax,'X (m)'); ylabel(ax,yname);
    graph = cell(2,2);
    if ishead
        graph{1,1}=plot(ax,nan,nan,'-o','LineWidth',1.8,'Color',color(1,:));
        graph{2,1}=plot(ax,nan,nan,'-o','LineWidth',2.4,'Color',color(2,:));
    else
        for s = 1:2
            graph{s,1}=plot(ax,nan,nan,'-o','LineWidth',1.6,'Color',color(s,:));
            graph{s,2}=plot(ax,nan,nan,'-','LineWidth',3.2,'Color',color(s,:));
        end
    end
    direction=plot(ax,nan,nan,'-','Color',[.14 .19 .27],'LineWidth',3);
    label=title(ax,r.label);
    frames = unique([1:4:numel(t),numel(t)]);
    for j = frames
        if ~ishandle(fig), return; end
        tick = tic;
        root = r.a.root(j,1:3).'-shift;
        f = root+.035*r.base_fwd(j,:).';
        if ishead
            b = r.beak(:,:,j)-shift*ones(1,4);
            p = r.head_origin(:,:,j)-shift*ones(1,5);
            set_line(graph{1,1},[root,p(:,1:4),b(:,1),b(:,2)],cols);
            set_line(graph{2,1},b(:,[4 3]),cols);
        else
            for s = 1:2
                p = r.leg_origin(:,:,s,j)-shift*ones(1,5);
                e = r.foot(:,:,s,j)-shift*ones(1,3);
                set_line(graph{s,1},[root,p,e(:,1)],cols);
                set_line(graph{s,2},e(:,2:3),cols);
                if r.a.contact(j,s), style='-'; else, style='--'; end
                set(graph{s,2},'LineStyle',style);
            end
        end
        set_line(direction,[root,f],cols);
        set(label,'String',sprintf('%s | %.2f s | %.2f m/s',r.label,t(j),r.base_speed(j)));
        drawnow;
        pause(max(0,.020-toc(tick)));
    end
end
end

function set_line(handle,p,cols)
set(handle,'XData',p(cols(1),:),'YData',p(cols(2),:));
end

function R = quat_matrix(q)
q = q(:)/norm(q);
w=q(1); u=q(2:4);
U=[0 -u(3) u(2); u(3) 0 -u(1); -u(2) u(1) 0];
R=(w*w-u.'*u)*eye(3)+2*u*u.'+2*w*U;
end
