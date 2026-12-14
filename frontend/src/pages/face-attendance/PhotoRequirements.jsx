// A poor enrolment photo only shows up later as a student who never matches at
// attendance time, so the rules are spelled out before the photo is taken.
// Shared by both enrolment modes (and the bulk queue, via LiveEnrollCapture).
const COMMON = [
  'One student only — exactly one face in the picture.',
  'Head and shoulders, with the face filling most of the frame.',
  'Looking at the camera, eyes open, face not covered by hair.',
  'Good light from the front — not in front of a bright window or lamp.',
  'No cap, mask or sunglasses. Normal glasses the student always wears are fine.',
]

const BY_MODE = {
  live: [
    'You will take 3 shots: looking straight, head turned slightly left, then slightly right.',
    'Use the back camera to photograph the student, or the front camera if they face the screen.',
  ],
  photo: [
    'JPG, PNG or WebP. A sharp photo taken now works best — not a photo of a printed photo.',
    'For better matching, enroll 2–3 photos at slightly different angles.',
    'Not accepted: group photos, blurry or dark photos, side views.',
  ],
}

export default function PhotoRequirements({ mode = 'live' }) {
  return (
    <details open className="p-3 bg-gray-50 border border-gray-200 rounded-lg text-xs text-gray-700" data-testid="photo-requirements">
      <summary className="cursor-pointer font-semibold text-gray-800">Photos we need</summary>
      <ul className="list-disc pl-4 mt-2 space-y-0.5">
        {[...COMMON, ...BY_MODE[mode]].map((rule) => <li key={rule}>{rule}</li>)}
      </ul>
    </details>
  )
}
