function [anchor, axis_now, points, R] = microduck_chain_fk(anchor0, axis0, points0, q)
%MICRODUCK_CHAIN_FK Rotating rigid-body chain in trunk coordinates.
% All positions are in meters, axis columns are unit vectors, q is in radians.
% If q has four angles, the same function evaluates the head before the jaw.
R = eye(3);
b = zeros(3,1);
anchor = zeros(3,numel(q));
axis_now = zeros(3,numel(q));
for j = 1:numel(q)
    p = anchor0(:,j);
    axis = axis0(:,j);
    anchor(:,j) = R*p+b;
    axis_now(:,j) = R*axis;
    K = [0 -axis(3) axis(2); axis(3) 0 -axis(1); -axis(2) axis(1) 0];
    Q = eye(3)+sin(q(j))*K+(1-cos(q(j)))*K*K;
    b = b+R*(p-Q*p);
    R = R*Q;
end
points = R*points0+b*ones(1,size(points0,2));
end
