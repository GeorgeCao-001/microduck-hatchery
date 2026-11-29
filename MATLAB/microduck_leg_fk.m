function [joints, foot, J, jointAxes] = microduck_leg_fk(geom, q, side)
%MICRODUCK_LEG_FK Rigid-chain kinematics from the MJCF zero geometry.
% q has 5 angles in radians. Side is 1 (left) or 2 (right).
% Foot columns are site, heel and toe. Output is in the trunk frame.
% J is the 3-by-5 translational Jacobian of the official foot site.
anchors = geom.anchors0(:,:,side);
axes0 = geom.axes0(:,:,side);
R = eye(3);
b = zeros(3,1);
joints = zeros(3,5);
jointAxes = zeros(3,5);
for k = 1:5
    p = anchors(:,k);
    u = axes0(:,k);
    joints(:,k) = R*p + b;
    jointAxes(:,k) = R*u;
    U = [0 -u(3) u(2); u(3) 0 -u(1); -u(2) u(1) 0];
    A = eye(3) + sin(q(k))*U + (1-cos(q(k)))*(U*U);
    b = b + R*(p-A*p);
    R = R*A;
end
foot = R*geom.foot_points0(:,:,side) + b*ones(1,3);
J = zeros(3,5);
for k = 1:5
    J(:,k) = cross(jointAxes(:,k),foot(:,1)-joints(:,k));
end
end
