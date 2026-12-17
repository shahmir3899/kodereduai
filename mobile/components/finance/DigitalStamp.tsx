import React from 'react';
import Svg, { Circle, G, Path, Text } from 'react-native-svg';
import { stampLetters, type VoucherStamp } from '../../services/feeVouchers';

const BLUE = '#185FA5';

// The round digital stamp, drawn like the PDF's (finance/voucher_stamp.py) and the web's DigitalStamp.jsx.
export default function DigitalStamp({ stamp, size }: { stamp: VoucherStamp; size: number }) {
  const line = (text: string, y: number, fontSize: number, fontWeight: 'bold' | 'normal' = 'bold') => (
    <Text x={0} y={y} fontSize={fontSize} fontWeight={fontWeight} fontFamily="sans-serif" fill={BLUE} textAnchor="middle">{text}</Text>
  );
  const arc = (letters: ReturnType<typeof stampLetters>) => letters.map((l, i) => (
    <G key={i} rotation={l.angle}>{line(l.ch, l.y, l.size)}</G>
  ));
  return (
    <Svg width={size} height={size} viewBox="-52 -52 104 104" accessibilityLabel={`Digital stamp: ${stamp.name}, digitally issued`}>
      <G rotation={-10}>
        <Circle cx={0} cy={0} r={50} fill="#fff" stroke={BLUE} strokeWidth={2} />
        <Circle cx={0} cy={0} r={47} fill="none" stroke={BLUE} strokeWidth={0.7} />
        <Circle cx={0} cy={0} r={34} fill="none" stroke={BLUE} strokeWidth={0.7} />
        {arc(stampLetters(stamp.name, 10, 37, 205))}
        {arc(stampLetters('FEE VOUCHER', 7.75, 43.25, 110, false))}
        <Path d="M-7.5 -20l5.5 5.5l10.5 -11.5" fill="none" stroke={BLUE} strokeWidth={2.4} strokeLinecap="round" />
        {line('DIGITALLY', -1, 10)}
        {line('ISSUED', 10, 10)}
        {line(stamp.date, 21, 7.25, 'normal')}
      </G>
    </Svg>
  );
}
