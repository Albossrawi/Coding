// Local stand-in for the Power Automate flow "DSV-GetTracking" and the
// Power Fx ID parsing in the app. Each function mirrors one step of README.md
// so the logic can be tested outside Power Platform.

const DSV_ENDPOINT = 'https://mydsv.com/app/search/shipment/';

// Mirrors the Power Fx in the "Track" button:
//   If("id=" in link, First(Split(Last(Split(link, "id=")).Value, "&")).Value, Trim(link))
// Note: Power Fx `in` is case-insensitive, Split is case-sensitive.
function extractId(link) {
  const text = String(link ?? '');
  if (text.toLowerCase().includes('id=')) {
    const afterId = text.split('id=').pop();
    return afterId.split('&')[0];
  }
  return text.trim();
}

// Mirrors the flow's "Select" (Milestones) + "Response" body.
function transform(raw) {
  const loc = (p) => (p ? `${p.formattedLocation ?? ''}, ${p.countryCode ?? ''}` : ', ');
  const milestones = (raw?.milestones ?? []).map((m) => ({
    step: m?.milestoneType ?? '',
    date: m?.date?.dateFrom ?? '',
    estimation: m?.date?.dateEstimation ?? '',
    place: m?.location?.place === '-' ? '' : m?.location?.place ?? '', // DSV uses "-" for hubs with no name
    country: m?.location?.countryCode ?? '',
    done: Boolean(m?.checked),
  }));
  return {
    shipmentId: (raw?.calculatedShipmentId ?? [])[0] ?? '',
    status: raw?.status ?? '',
    mode: raw?.modeOfTransport ?? '',
    from: loc(raw?.shipper),
    to: loc(raw?.consignee),
    milestones,
  };
}

// Mirrors the flow's "HTTP" step plus the not-found branch.
// Returns { statusCode, body } like the flow's Response action.
async function getTracking(publicId, fetchImpl = fetch) {
  if (!/^[0-9a-f-]{36}$/i.test(publicId)) {
    return { statusCode: 400, body: { error: 'INVALID_ID', milestones: [] } };
  }
  const res = await fetchImpl(`${DSV_ENDPOINT}${encodeURIComponent(publicId)}?detailedMilestones=true`, {
    headers: { Accept: 'application/json' },
  });
  if (res.status === 404) {
    return { statusCode: 404, body: { error: 'NOT_FOUND', milestones: [] } };
  }
  if (!res.ok) {
    return { statusCode: 502, body: { error: `DSV_HTTP_${res.status}`, milestones: [] } };
  }
  return { statusCode: 200, body: transform(await res.json()) };
}

module.exports = { extractId, transform, getTracking, DSV_ENDPOINT };
