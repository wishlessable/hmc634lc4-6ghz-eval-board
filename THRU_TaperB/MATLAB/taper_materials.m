function mat = taper_materials
% FEM material parameters for the coupon's original stack and copper profile.
% Bare lookup speeds up the shape sweep. The final board is solved directly.
    here=fileparts(mfilename('fullpath'));
    src=fullfile(here,'..','..','THRU','MATLAB');
    old=path; clean=onCleanup(@()path(old)); %#ok<NASGU>
    addpath(src);
    g=struct('width_mm',.306,'gap_mm',.20,'height_mm',.2104,'erSubstrate',4.4, ...
        'dfSubstrate',.020,'erMask',3.8,'dfMask',.030,'copper_mm',.04064, ...
        'etchNarrowing_mm',.01778,'maskTop_mm',.01524,'maskSlot_mm',.03048);
    mat.main=thru_cross_section(g,.00045,4);
    mat.width=unique([.14:.025:.54,.306,.52])';
    mat.gap=[.20,.215,.24,.28,.36]';
    mat.values=zeros(numel(mat.width),numel(mat.gap),4);
    for j=1:numel(mat.gap)
        for i=1:numel(mat.width)
            g.width_mm=mat.width(i); g.gap_mm=mat.gap(j);
            sec=thru_cross_section(g,.0012,4);
            mat.values(i,j,:)=[sec.externalL,sec.C(1),sec.currentFactor,sec.lossTangent(1)];
        end
    end
    save(fullfile(here,'taper_materials_cache.mat'),'mat');
end
