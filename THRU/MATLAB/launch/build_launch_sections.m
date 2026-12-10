function slices = build_launch_sections(maxSlice_mm,meshStep_mm,profile)
% One end of the RevA coupon, from the routed edge to the uniform-line plane.
% Bare-copper quasi-TEM cross-sections; dimensions in the input CSV come
% from the union of the actual KiCad pads, tracks, taper polygons and pours.
    if nargin<1, maxSlice_mm=0.07; end
    if nargin<2, meshStep_mm=0.0012; end
    here=fileparts(mfilename('fullpath'));
    if nargin<3, profile=readtable(fullfile(here,'THRU_launch_profile.csv')); end
    assert(abs(profile.x0_mm(1))<1e-10 && all(profile.x1_mm>profile.x0_mm) && ...
        all(abs(profile.x1_mm(1:end-1)-profile.x0_mm(2:end))<1e-9));
    oldPath=path; cleanup=onCleanup(@()path(oldPath)); %#ok<NASGU>
    addpath(fileparts(here));
    % Same stack, smooth copper and etch profile used for the reference .s2p.
    g.erSubstrate=4.4; g.dfSubstrate=0.020; g.erMask=3.8; g.dfMask=0.030;
    g.copper_mm=0.04064; g.etchNarrowing_mm=0.01778;
    g.maskTop_mm=0.01524; g.maskSlot_mm=0.03048;
    % Preserve the changes in copper geometry, the L2 setback and all
    % three possible point-contact planes along the 0.74 mm launch pin.
    breaks=unique([profile.x0_mm;profile.x1_mm;0;0.37;0.74]);
    boundaries=breaks(1);
    for k=1:numel(breaks)-1
        pieces=ceil((breaks(k+1)-breaks(k))/maxSlice_mm);
        x=linspace(breaks(k),breaks(k+1),pieces+1);
        boundaries=[boundaries,x(2:end)]; %#ok<AGROW>
    end
    start=boundaries(1:end-1)'; stop=boundaries(2:end)';
    midpoint=(start+stop)/2;
    row=discretize(midpoint,[profile.x0_mm;profile.x1_mm(end)]);
    fraction=(midpoint-profile.x0_mm(row))./(profile.x1_mm(row)-profile.x0_mm(row));
    width=profile.w0_mm(row)+fraction.*(profile.w1_mm(row)-profile.w0_mm(row));
    gap=profile.gap0_mm(row)+fraction.*(profile.gap1_mm(row)-profile.gap0_mm(row));
    % First 0.2505 mm has no L2 copper. Approximate its distant return by
    % the underside metal clamp across the board thickness; local 3-D edge
    % fringing and the actual metal roof over the pad are not resolved.
    height=0.2104*ones(size(width));
    height(~logical(profile.has_L2(row)))=1.59;
    [configs,~,which]=unique([width,gap,height],'rows','stable');
    params=zeros(size(configs,1),4);
    for k=1:size(configs,1)
        g.width_mm=configs(k,1); g.gap_mm=configs(k,2); g.height_mm=configs(k,3);
        p=thru_cross_section(g,meshStep_mm,4);
        params(k,:)=[p.externalL,p.C(1),p.currentFactor,p.lossTangent(1)];
    end
    slices=table(start,stop,width,gap,height,params(which,1),params(which,2), ...
        params(which,3),params(which,4),'VariableNames',{'x0','x1','width','gap', ...
        'height','L','C','currentFactor','lossTangent'});
    assert(abs(sum(stop-start)-profile.x1_mm(end))<1e-10 && min(gap)>0);
    assert(all(slices.L>0 & slices.C>0 & slices.currentFactor>0 & slices.lossTangent>0));
    fprintf('Launch profile: %d slices / %d distinct cross-sections.\n',size(slices,1),size(configs,1));
end
