// Liner notes for the track on air, from the homebox liner-notes service (MusicBrainz, Wikipedia, Cam's notes).
// Grounded: when there is no card worth reading from, the segment stands down instead of inventing one.
export const description =
  'Fact card for the track on air: { available, artist, title, facts[{fact,source}], artist_story, your_notes }. Use only these facts.';

export default async function linerNotes(ctx, state, services) {
  const track = services.nowPlaying();
  if (!track?.artist || !track?.title) return { available: false };
  const id = `${track.artist}|${track.title}`;
  if (state.lastId === id) return { available: false }; // one note per play
  const base = process.env.LINER_NOTES_URL || 'http://liner-notes:8790';
  const url = `${base}/card?artist=${encodeURIComponent(track.artist)}&title=${encodeURIComponent(track.title)}` +
    (track.album ? `&album=${encodeURIComponent(track.album)}` : '');
  try {
    const res = await fetch(url, { signal: AbortSignal.timeout(6500) });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const card = await res.json();
    if (!card.available) return { available: false };
    state.lastId = id;
    return {
      available: true,
      artist: card.artist,
      title: card.title,
      album: card.album,
      facts: (card.facts || []).slice(0, 8),
      artist_story: card.artist_story?.fact || null,
      your_notes: card.your_notes?.fact || null,
    };
  } catch (err) {
    services.log(`liner-notes: ${err.message}`);
    return { available: false };
  }
}
