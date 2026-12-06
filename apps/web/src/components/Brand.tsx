import { MARK, WORDMARK } from "./brandPaths";

// The Ellanga logo: the mark (Sri Lanka as a cascade of channels and tanks) and the "ellanga" wordmark.
// Colours follow the theme through --logo-navy and --logo-teal.

export function BrandMark({ height = 38, className = "" }: { height?: number; className?: string }) {
  return (
    <svg
      className={className}
      height={height}
      width={Math.round((height * MARK.width) / MARK.height)}
      viewBox={`0 0 ${MARK.width} ${MARK.height}`}
      aria-hidden="true"
      focusable="false"
    >
      <g className="logo-navy">
        {MARK.navy.map((d) => (
          <path key={d.slice(0, 24)} d={d} />
        ))}
      </g>
      <g className="logo-teal">
        {MARK.teal.map((d) => (
          <path key={d.slice(0, 24)} d={d} />
        ))}
      </g>
    </svg>
  );
}

export function BrandWordmark({ height = 20, className = "" }: { height?: number; className?: string }) {
  return (
    <svg
      className={className}
      height={height}
      width={Math.round((height * WORDMARK.width) / WORDMARK.height)}
      viewBox={`0 0 ${WORDMARK.width} ${WORDMARK.height}`}
      aria-hidden="true"
      focusable="false"
    >
      <g className="logo-navy">
        {WORDMARK.navy.map((d) => (
          <path key={d.slice(0, 24)} d={d} />
        ))}
      </g>
    </svg>
  );
}
