function M=taper_uniform(section,edgeToLine_mm,f)
% Original 42 mm coupon, unchanged mask openings ending 6.48 mm from either edge.
    bare=6.48-edgeToLine_mm;
    masked=42-2*6.48;
    assert(bare>=0 && abs(2*(edgeToLine_mm+bare)+masked-42)<1e-11);
    w=2*pi*f(:);
    z=1i*w*section.externalL+(1+1i)*sqrt(pi*f(:)*4*pi*1e-7/5.8e7)*section.currentFactor;
    y=w.*section.C(:)'.*(1i+section.lossTangent(:)');
    gamma=sqrt(z.*y);
    zc=sqrt(z./y);
    A=line(gamma(:,1)*bare*1e-3,zc(:,1));
    B=line(gamma(:,2)*masked*1e-3,zc(:,2));
    M=pagemtimes(pagemtimes(A,B),A);
end

function M=line(gl,zc)
    M=zeros(2,2,numel(gl));
    M(1,1,:)=cosh(gl); M(2,2,:)=cosh(gl);
    M(1,2,:)=zc.*sinh(gl); M(2,1,:)=sinh(gl)./zc;
end
