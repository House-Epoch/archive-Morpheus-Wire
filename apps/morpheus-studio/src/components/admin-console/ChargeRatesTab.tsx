import { useEffect, useState } from 'react';
import { RefreshCw } from 'lucide-react';
import {
  createChargeRate,
  fetchChargeRates,
  setOverdraftFloor,
  type ChargeRatesResponse,
} from '../../lib/adminConsoleApi';

export function ChargeRatesTab({
  teamId,
  accessToken,
}: {
  teamId: string;
  accessToken: string;
}) {
  const [data, setData] = useState<ChargeRatesResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [slot, setSlot] = useState('_default');
  const [rateKind, setRateKind] = useState('derived_markup');
  const [usdPerCredit, setUsdPerCredit] = useState('0.10');
  const [markup, setMarkup] = useState('1.857142857');
  const [creditsPerUnit, setCreditsPerUnit] = useState('0.05');
  const [reason, setReason] = useState('');
  const [belowCostAck, setBelowCostAck] = useState(false);
  const [activateNow, setActivateNow] = useState(false);
  const [floorTier, setFloorTier] = useState('trial');
  const [floorCredits, setFloorCredits] = useState('0');
  const [floorReason, setFloorReason] = useState('');

  const load = async () => {
    try {
      const next = await fetchChargeRates(teamId, { accessToken });
      setData(next);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load rates');
    }
  };

  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [teamId, accessToken]);

  const saveRate = async () => {
    setBusy(true);
    try {
      await createChargeRate(
        teamId,
        {
          slot,
          rateKind,
          unit: data?.slots.find((item) => item.slot === slot)?.unit || 'job',
          usdPerCredit: rateKind === 'derived_markup' ? Number(usdPerCredit) : null,
          markup: rateKind === 'derived_markup' ? Number(markup) : null,
          creditsPerUnit: rateKind === 'fixed_credits_per_unit' ? Number(creditsPerUnit) : null,
          belowCostAck,
          reason,
          status: activateNow ? 'active' : 'draft',
        },
        { accessToken },
      );
      setReason('');
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Save failed');
    } finally {
      setBusy(false);
    }
  };

  const saveFloor = async () => {
    setBusy(true);
    try {
      await setOverdraftFloor(
        teamId,
        { tierId: floorTier, floorCredits: Number(floorCredits), reason: floorReason },
        { accessToken },
      );
      setFloorReason('');
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Floor save failed');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div>
      <p className="admin-console-eyebrow" style={{ marginBottom: 8 }}>
        Super-admin only. Drafts bill nobody. Activation cannot backdate.
        The live bill still follows Python until the cost router is flipped.
      </p>
      {error ? <div className="admin-console-usage-error">{error}</div> : null}
      <div style={{ display: 'flex', justifyContent: 'flex-end', marginBottom: 10 }}>
        <button type="button" className="admin-console-usage-refresh" onClick={() => void load()}>
          <RefreshCw size={14} />
        </button>
      </div>

      <div className="admin-console-jobs-table-wrapper" style={{ marginBottom: 18 }}>
        <table className="admin-console-jobs-table">
          <thead>
            <tr>
              <th>Slot</th>
              <th>Kind</th>
              <th>Unit</th>
              <th>$/credit</th>
              <th>Markup</th>
              <th>CR / unit</th>
              <th>Source</th>
            </tr>
          </thead>
          <tbody>
            {(data?.slots || []).map((item) => (
              <tr key={item.slot}>
                <td>
                  <strong>{item.slot}</strong>
                  <div>{item.label}</div>
                </td>
                <td>{item.rate.rateKind}</td>
                <td>{item.rate.unit}</td>
                <td>{item.rate.usdPerCredit ?? '—'}</td>
                <td>{item.rate.markup ?? '—'}</td>
                <td>{item.rate.creditsPerUnit ?? '—'}</td>
                <td>{item.rate.source}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="admin-console-card" style={{ marginBottom: 18 }}>
        <p className="admin-console-eyebrow">Write a rate</p>
        <div style={{ display: 'grid', gap: 8, maxWidth: 520 }}>
          <label>
            Slot
            <select value={slot} onChange={(event) => setSlot(event.target.value)}>
              {(data?.slots || []).map((item) => (
                <option key={item.slot} value={item.slot}>
                  {item.slot}
                </option>
              ))}
            </select>
          </label>
          <label>
            Kind
            <select value={rateKind} onChange={(event) => setRateKind(event.target.value)}>
              {(data?.rateKinds || ['derived_markup']).map((kind) => (
                <option key={kind} value={kind}>
                  {kind}
                </option>
              ))}
            </select>
          </label>
          {rateKind === 'derived_markup' ? (
            <>
              <label>
                USD per credit
                <input value={usdPerCredit} onChange={(event) => setUsdPerCredit(event.target.value)} />
              </label>
              <label>
                Markup (1.857… = 65% GM)
                <input value={markup} onChange={(event) => setMarkup(event.target.value)} />
              </label>
            </>
          ) : null}
          {rateKind === 'fixed_credits_per_unit' ? (
            <>
              <label>
                Credits per unit
                <input value={creditsPerUnit} onChange={(event) => setCreditsPerUnit(event.target.value)} />
              </label>
              <label>
                <input
                  type="checkbox"
                  checked={belowCostAck}
                  onChange={(event) => setBelowCostAck(event.target.checked)}
                />{' '}
                Below-cost acknowledgement
              </label>
            </>
          ) : null}
          <label>
            Reason (required)
            <input value={reason} onChange={(event) => setReason(event.target.value)} />
          </label>
          <label>
            <input
              type="checkbox"
              checked={activateNow}
              onChange={(event) => setActivateNow(event.target.checked)}
            />{' '}
            Activate now (cannot backdate)
          </label>
          <button type="button" className="admin-console-back" onClick={() => void saveRate()} disabled={busy}>
            {activateNow ? 'Activate rate' : 'Save draft'}
          </button>
        </div>
      </div>

      <div className="admin-console-card" style={{ marginBottom: 18 }}>
        <p className="admin-console-eyebrow">Overdraft floors</p>
        <table className="admin-console-jobs-table">
          <thead>
            <tr>
              <th>Tier</th>
              <th>Floor (credits)</th>
              <th>Source</th>
            </tr>
          </thead>
          <tbody>
            {Object.values(data?.floors || {}).map((floor) => (
              <tr key={floor.tierId}>
                <td>{floor.tierId}</td>
                <td>{floor.floorCredits}</td>
                <td>{floor.source}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <div style={{ display: 'grid', gap: 8, maxWidth: 420, marginTop: 12 }}>
          <label>
            Tier
            <select value={floorTier} onChange={(event) => setFloorTier(event.target.value)}>
              {Object.keys(data?.floors || { trial: true }).map((tier) => (
                <option key={tier} value={tier}>
                  {tier}
                </option>
              ))}
            </select>
          </label>
          <label>
            Floor credits (trial must stay 0)
            <input value={floorCredits} onChange={(event) => setFloorCredits(event.target.value)} />
          </label>
          <label>
            Reason
            <input value={floorReason} onChange={(event) => setFloorReason(event.target.value)} />
          </label>
          <button type="button" className="admin-console-back" onClick={() => void saveFloor()} disabled={busy}>
            Set floor
          </button>
        </div>
      </div>
    </div>
  );
}
