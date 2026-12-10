function section = thru_cross_section(g, edgeStep_mm, box_mm)
% Quasi-TEM parameters of the bare and masked grounded CPW, per metre.
% Triangular linear FEM of a half cross-section. The centreline is a
% symmetry plane, the signal is at 1 V, and L2 and both side grounds are
% at 0 V. The outer box is a distant numerical boundary.
% All input geometry is in mm. Physical mesh coordinates used below are m.
    half = g.width_mm / 2;
    side = half + g.gap_mm;
    h = g.height_mm;
    t = g.copper_mm;
    x = gradedAxis([0, half, half+g.maskTop_mm, side-g.maskTop_mm, side, ...
                    side+0.30, box_mm], edgeStep_mm);
    y = gradedAxis([0, h, h+g.maskSlot_mm, h+t, h+t+g.maskTop_mm, ...
                    h+0.30, box_mm], edgeStep_mm);
    [xRef,yRef] = meshgrid(x,y);

    % Etch narrows the trace top and also pulls back the side ground tops.
    sideOffset = interp1([0,half,side,side+0.30,box_mm], ...
        [0,-g.etchNarrowing_mm/2,g.etchNarrowing_mm/2,0,0],x);
    xActual = xRef + sideOffset .* min(max((yRef-h)/t,0),1);
    xMetres = xActual(:)*1e-3;
    yMetres = yRef(:)*1e-3;
    id = reshape(1:numel(xRef),size(xRef));
    sw=id(1:end-1,1:end-1); se=id(1:end-1,2:end);
    nw=id(2:end,1:end-1);   ne=id(2:end,2:end);
    tri = [sw(:),se(:),ne(:); sw(:),ne(:),nw(:)];
    tx=xMetres(tri); ty=yMetres(tri);
    twiceArea = (tx(:,2)-tx(:,1)).*(ty(:,3)-ty(:,1)) ...
              - (tx(:,3)-tx(:,1)).*(ty(:,2)-ty(:,1));
    assert(all(twiceArea>0),'Invalid triangular mesh');
    bx = ty(:,[2 3 1])-ty(:,[3 1 2]);
    by = tx(:,[3 1 2])-tx(:,[2 3 1]);
    i = [1 2 3 1 2 3 1 2 3];
    j = [1 1 1 2 2 2 3 3 3];
    row = tri(:,i); col = tri(:,j);
    stiffness = (bx(:,i).*bx(:,j) + by(:,i).*by(:,j))./(2*twiceArea);

    % Material interfaces and etched copper sidewalls follow mesh edges.
    xc=mean(xRef(tri),2); yc=mean(yRef(tri),2);
    substrate=yc<h;
    metalCell=yc>h & yc<h+t & (xc<half | xc>side);
    shoulder=xc<half+g.maskTop_mm | xc>side-g.maskTop_mm;
    maskHeight=g.maskSlot_mm*ones(size(yc));
    maskHeight(shoulder)=t+g.maskTop_mm;
    mask=yc>h & yc<h+maskHeight & ~metalCell;

    tol=1e-10;
    copperLevel = yRef(:)>=h-tol & yRef(:)<=h+t+tol;
    signal = copperLevel & xRef(:)<=half+tol;
    copperGround = (copperLevel & xRef(:)>=side-tol) | yRef(:)==0;
    farWall = xRef(:)==x(end) | yRef(:)==y(end);
    free = ~(signal | copperGround | farWall);
    eps0 = 8.8541878128e-12;
    c0 = 299792458;
    air = ones(size(xc));
    [vacuumC,~,vacuumField2] = electrostatic(air);

    % For a non-magnetic quasi-TEM line the vacuum surface charge, divided
    % by total signal charge, gives the normalised RF surface current K/I.
    % Integrate (K/I)^2 around the signal and all physical return surfaces.
    % The artificial far-wall surface is excluded. Factor 2 mirrors x>=0.
    surfaceLength = zeros(size(xc));
    for n=1:3
        m=mod(n,3)+1;
        a=tri(:,n); b=tri(:,m);
        onMetal=~metalCell & ((signal(a)&signal(b)) | (copperGround(a)&copperGround(b)));
        length_m=hypot(tx(:,n)-tx(:,m),ty(:,n)-ty(:,m));
        surfaceLength(onMetal)=surfaceLength(onMetal)+length_m(onMetal);
    end
    section.currentFactor=2*(eps0/vacuumC)^2*sum(surfaceLength.*vacuumField2); % 1/m
    section.externalL=1/(c0^2*vacuumC); % H/m

    erBare=air;
    erBare(substrate)=g.erSubstrate;
    erMasked=erBare;
    erMasked(mask)=g.erMask;
    [bareC, barePartialC] = electrostatic(erBare);
    [maskedC, maskedPartialC] = electrostatic(erMasked);
    section.C=[bareC, maskedC]; % F/m, order: bare, masked
    section.effectiveEr=section.C/vacuumC;
    section.lossTangent=[sum(barePartialC(substrate))*g.dfSubstrate/bareC, ...
        (sum(maskedPartialC(substrate))*g.dfSubstrate ...
        +sum(maskedPartialC(mask))*g.dfMask)/maskedC];
    section.losslessZ=sqrt(section.externalL./section.C);
    section.nodes=numel(id);

    function [C,partialC,field2] = electrostatic(er)
        elementMatrix=er.*stiffness;
        K=sparse(row(:),col(:),elementMatrix(:),numel(id),numel(id));
        v=double(signal);
        rhs=-K*v;
        v(free)=K(free,free)\rhs(free);
        gx=sum(bx.*v(tri),2)./twiceArea;
        gy=sum(by.*v(tri),2)./twiceArea;
        field2=gx.^2+gy.^2;
        % 2 x mirror symmetry, triangular area = twiceArea/2, deltaV = 1.
        partialC=eps0*er.*field2.*twiceArea;
        C=sum(partialC);
    end
end

function axis_mm = gradedAxis(breaks,step)
% Refine at each specified interface, especially the four copper corners.
    axis_mm=breaks(1);
    for n=1:numel(breaks)-1
        halfSpan=(breaks(n+1)-breaks(n))/2;
        spacing=step;
        while sum(spacing)<halfSpan
            spacing(end+1)=min(spacing(end)*1.18,0.07); %#ok<AGROW>
        end
        spacing=spacing*(halfSpan/sum(spacing));
        interval=breaks(n)+cumsum([spacing,fliplr(spacing)]);
        interval(end)=breaks(n+1);
        axis_mm=[axis_mm,interval]; %#ok<AGROW>
    end
end
