import { stampLetters } from './voucherSettings'

const BLUE = '#185FA5'

/** The round digital stamp, drawn like the PDF's (finance/voucher_stamp.py). */
export default function DigitalStamp({ stamp, className = '' }) {
  const arc = (letters) => letters.map((l, i) => (
    <text key={i} transform={`rotate(${l.angle}) translate(0 ${l.y})`} fontSize={l.size} fontWeight="700">{l.ch}</text>
  ))
  return (
    <svg viewBox="-52 -52 104 104" className={className} role="img" aria-label={`Digital stamp: ${stamp.name}, digitally issued`}>
      <g transform="rotate(-10)" fontFamily="Helvetica, Arial, sans-serif" textAnchor="middle" fill={BLUE}>
        <g fill="#fff" stroke={BLUE}>
          <circle r="50" strokeWidth="2" /><circle r="47" strokeWidth="0.7" /><circle r="34" strokeWidth="0.7" />
        </g>
        {arc(stampLetters(stamp.name, 10, 37, 205))}
        {arc(stampLetters('FEE VOUCHER', 7.75, 43.25, 110, false))}
        <path d="M-7.5 -20l5.5 5.5l10.5 -11.5" fill="none" stroke={BLUE} strokeWidth="2.4" strokeLinecap="round" />
        <text y="-1" fontSize="10" fontWeight="700">DIGITALLY</text>
        <text y="10" fontSize="10" fontWeight="700">ISSUED</text>
        <text y="21" fontSize="7.25">{stamp.date}</text>
      </g>
    </svg>
  )
}
