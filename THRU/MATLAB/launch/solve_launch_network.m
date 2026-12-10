function [out,ends] = solve_launch_network(slices,baseline)
% Cascaded two-ports for a 292-J-P-EP-ST-EL-01 at each end of the RevA THRU.
% Reference case: two matched connector bodies operating at their published
% individual insertion-loss limit, and a point contact midway along the pin.
% Sensitivity cases are illustrative circuits, not measured connector models.
    f=baseline.Frequencies(:);
    z0=50;
    assert(baseline.NumPorts==2 && isequal(baseline.Impedance,z0));
    lineABCD=s2abcd(baseline.Parameters,z0);
    w=2*pi*f;
    rs=sqrt(pi*f*(4*pi*1e-7)/5.8e7);
    parts=cell(1,size(slices,1));
    for k=1:numel(parts)
        series=1i*w*slices.L(k)+(1+1i)*rs*slices.currentFactor(k);
        shunt=w*slices.C(k)*(slices.lossTangent(k)+1i);
        distance_m=(slices.x1(k)-slices.x0(k))*1e-3;
        parts{k}=lineMatrix(sqrt(series.*shunt)*distance_m,sqrt(series./shunt));
    end

    % Reference plane to board stop: 9.66 mm, print Rev C. The 0.74 mm pin
    % projects onto the board. Effective current transfer is approximated by
    % a point tap (nominal 0.37 mm). The copper outside the tap is an OPEN
    % stub; only the copper from the tap inwards is in the series RF path.
    taps=[0.37,0,0.74];
    modes={'matched','seriesL','shuntC'};
    ilSpec=0.035*sqrt(f/1e9); % dB per connector, maximum specified |S21| loss
    rho=(1.10-1)/(1.10+1);
    xnorm=2*rho/sqrt(1-rho^2)*f/6e9;
    % 1.10 is a typical VSWR on Samtec's TEST BOARD. We use this scale only
    % for residual-reactance examples. It is not a connector-only RF spec.
    ends=cell(numel(taps)*numel(modes),1);
    for p=1:numel(taps)
        tap=taps(p);
        outward=eyeStack(f); inward=eyeStack(f);
        for k=1:numel(parts)
            if slices.x1(k)<=tap+1e-10
                outward=pagemtimes(outward,parts{k});
            else
                assert(slices.x0(k)>=tap-1e-10,'Mesh crosses a contact plane');
                inward=pagemtimes(inward,parts{k});
            end
        end
        % Reverse edge->tap into tap->open-edge. With I_load=0, Yin=C/A.
        outward=reverseTwoPort(outward);
        stub=eyeStack(f);
        stub(2,1,:)=outward(2,1,:)./outward(1,1,:);
        boardEnd=pagemtimes(stub,inward);
        if p==1
            out.padOnly=assembly(boardEnd,lineABCD,boardEnd,z0);
        end
        for m=1:numel(modes)
            reactance=eyeStack(f);
            mismatchLoss=zeros(size(f));
            if m>1
                if strcmp(modes{m},'seriesL')
                    reactance(1,2,:)=1i*z0*xnorm;
                else
                    reactance(2,1,:)=1i*xnorm/z0;
                end
                mismatchLoss=10*log10(1+(xnorm/2).^2);
            end
            % Keep isolated per-connector |S21| at the SAME spec-limit value
            % in all cases. Remove the lossless reactance's mismatch loss
            % before assigning the remaining attenuation to the 50-ohm body.
            matchedLoss=ilSpec-mismatchLoss;
            assert(all(matchedLoss>=0));
            airDelay=(9.66+tap)*1e-3/299792458; % approximate phase only
            gl=log(10)/20*matchedLoss+1i*w*airDelay;
            connector=pagemtimes(lineMatrix(gl,z0),reactance);
            single=abcd2s(connector,z0);
            assert(max(abs(20*log10(abs(squeeze(single(2,1,:))))+ilSpec))<1e-9);
            ends{(p-1)*numel(modes)+m}=pagemtimes(connector,boardEnd);
        end
    end
    % Keep one row at 6 GHz for each of the 81 left/right combinations.
    out.reference=assembly(ends{1},lineABCD,ends{1},z0);
    out.minDB=inf(numel(f),2);
    out.maxDB=-out.minDB;
    at6=find(f==6e9,1); assert(~isempty(at6));
    nEnd=numel(ends); nCase=nEnd^2;
    leftMode=strings(nCase,1); rightMode=leftMode;
    leftTap=zeros(nCase,1); rightTap=leftTap; db6=zeros(nCase,2);
    for a=1:nEnd
        for b=1:nEnd
            S=assembly(ends{a},lineABCD,ends{b},z0);
            mag=20*log10(abs([squeeze(S(1,1,:)),squeeze(S(2,1,:))]));
            out.minDB=min(out.minDB,mag); out.maxDB=max(out.maxDB,mag);
            n=(a-1)*nEnd+b;
            leftTap(n)=taps(ceil(a/numel(modes)));
            rightTap(n)=taps(ceil(b/numel(modes)));
            leftMode(n)=modes{mod(a-1,numel(modes))+1};
            rightMode(n)=modes{mod(b-1,numel(modes))+1};
            db6(n,:)=mag(at6,:);
            assert(max(abs(S(1,2,:)-S(2,1,:)),[],'all')<1e-10);
            % Largest eigenvalue of S'*S, evaluated for all frequencies.
            pwr=sum(abs(S).^2,[1 2]);
            detS=S(1,1,:).*S(2,2,:)-S(1,2,:).*S(2,1,:);
            eigMax=(pwr+sqrt(max(0,pwr.^2-4*abs(detS).^2)))/2;
            assert(all(eigMax<=1+1e-9,'all'),'Passive two-port check failed');
        end
    end
    out.cases6=table(leftTap,leftMode,rightTap,rightMode,db6(:,1),db6(:,2), ...
        'VariableNames',{'J1_contact_mm','J1_reactance','J2_contact_mm','J2_reactance','S11_dB','S21_dB'});
    % Exactly two spec-limit bodies separate the tap-to-tap pad-only network
    % from the matched reference case in forward magnitude.
    extra=-20*log10(abs(squeeze(out.reference(2,1,:)./out.padOnly(2,1,:))));
    assert(max(abs(extra-2*ilSpec))<1e-9);
    assert(max(abs(out.reference(1,1,:)-out.reference(2,2,:)),[],'all')<1e-10);
end

function T=eyeStack(f)
    T=repmat(eye(2),1,1,numel(f));
end

function T=lineMatrix(gl,impedance)
    T=zeros(2,2,numel(gl));
    T(1,1,:)=cosh(gl); T(2,2,:)=cosh(gl);
    T(1,2,:)=impedance.*sinh(gl); T(2,1,:)=sinh(gl)./impedance;
end

function rev=reverseTwoPort(T)
    % For reciprocal ABCD matrices (det=1), exchange A and D only.
    rev=T;
    rev(1,1,:)=T(2,2,:); rev(2,2,:)=T(1,1,:);
end

function S=assembly(left,line,right,z0)
    S=abcd2s(pagemtimes(pagemtimes(left,line),reverseTwoPort(right)),z0);
end
