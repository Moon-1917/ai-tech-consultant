// Small two-tone illustrations use the module's currentColor and local CSS palette.
export function ModuleArt({ module }: { module: string }) {
  const dark = "var(--art-dark)",
    light = "var(--art-light)",
    mid = "var(--art-mid)";
  return (
    <svg
      className="art"
      aria-hidden
      viewBox="0 0 152 124"
      fill="none"
      stroke={dark}
      strokeWidth="1.6"
      strokeLinejoin="round"
      strokeLinecap="round"
    >
      <defs>
        <pattern id={"grid-" + module} patternUnits="userSpaceOnUse" width="32" height="16">
          <path d="M0 8L16 0 32 8 16 16Z" strokeWidth=".7" opacity=".22" />
        </pattern>
      </defs>
      <path
        d="M0 73 70 38 152 74 152 85 75 124 0 87Z"
        stroke="none"
        fill={"url(#grid-" + module + ")"}
      />
      <path d="M22 85 78 58 141 85 86 113Z" fill={mid} opacity=".46" stroke="none" />
      {module === "Knowledge" ? (
        <g>
          <path fill={mid} d="M22 70 79 44 132 71V82L75 110 22 84Z" />
          <path fill="white" d="M75 99 130 72V81L75 108Z" />
          <path fill={light} d="M22 70 79 43 132 71 75 99Z" />
          <path d="M29 77v7m4-5v7m8-3 17 8M85 98l35-17" strokeWidth="1" />
          <path fill={light} d="M27 57V68L80 94 130 69V58L76 33Z" />
          <path fill="white" d="M28 59 77 83 77 91 28 67Z" />
          <path fill={mid} d="M27 57 78 33 130 58 79 84Z" />
          <path d="m93 81 20-10M33 65l27 13" strokeWidth="1" />
          <path fill={light} d="M19 50 72 24 132 50V56L80 81 19 55Z" />
          <path fill="white" d="M21 47 67 24Q86 19 99 33L128 44V51L79 77 21 49Z" />
          <path fill={mid} d="M78 76Q91 60 128 50V37Q106 40 78 63Z" />
          <path fill="white" d="M78 72Q59 53 21 49L20 34Q56 37 78 60Z" />
          <path fill={light} d="M78 63Q60 41 20 34L68 12Q97 14 106 29Q119 26 130 35Z" />
          <path fill="white" d="M78 63Q81 40 108 22L132 33Q97 45 78 63Z" />
          <path
            d="m38 32 30-14M46 35 77 21M54 38 85 24M64 41 90 29M68 46l15-7M94 43l15-13M102 41l14-10M28 44l23 8m-17-10 22 9"
            strokeWidth="1.1"
          />
          <path d="m50 65 9 4v14l-5-6-4 2z" fill={dark} />
        </g>
      ) : module === "Inbox" ? (
        <g>
          <path d="M30 44 81 12Q85 9 90 11L133 35V84L64 107 30 88Z" fill={mid} />
          <path d="m30 44 38 21 65-30-43-24Q85 9 81 12Z" fill={light} />
          <path d="m44 65 1-38 66-15q4-1 4 4v55L50 89Z" fill="white" />
          <path d="m52 34 23-5v7l-23 5Z" fill={mid} />
          <path d="m53 48 49-12M53 55l43-10M54 62l34-8" strokeWidth="1.3" />
          <path d="m30 44 33 20 70-29v48L65 108 30 89Z" fill={light} />
          <path d="m30 44 35 21v43L30 89Z" fill={mid} />
          <path d="m65 65 30 13q4 2 8-3l30-40v48l-68 25Z" fill="white" />
          <path d="M65 108 92 76 99 79 105 73 133 83Z" fill={light} />
          <path d="m19 61-11 5M21 71 6 78m15 2-9 4" />
          <circle cx="118" cy="29" r="15" fill={mid} />
          <path d="m111 29 5 5 10-11" strokeWidth="2.7" />
        </g>
      ) : (
        <g>
          <path d="m28 76 68-31 42 27v6l-64 33L28 85Z" fill={mid} />
          <path d="m28 76 68-31 42 27-65 32Z" fill="white" />
          <path d="m72 104 66-32v6l-66 33Z" fill={light} />
          <path d="M33 70V27L81 9l43 22v46L73 99Z" fill={mid} />
          <path d="M33 27 81 9l43 22-51 21Z" fill={light} />
          <path d="M73 99 72 37l48-19 10 6v52Z" fill="white" />
          <path d="m72 37 48-19 10 6-51 20v54l-6 2Z" fill={light} />
          <path d="m38 38 15 9m-14-3 20 11M38 61l25 14m-25-7 13 8M88 50l29-12m-29 19 22-9" />
          <path d="m82 33 19-8 6 3-19 8Z" fill={dark} />
          <path d="M93 79v-9m8 6V61m8 11V54" strokeWidth="4" />
          <circle cx="122" cy="78" r="17" fill={mid} />
          <path d="m115 78 5 5 10-11" strokeWidth="2.7" />
        </g>
      )}
      <path d="M17 15v11m-5.5-5.5h11M139 50v7m-3.5-3.5h7" opacity=".8" />
      <circle cx="29" cy="8" r="1.6" fill={dark} stroke="none" />
    </svg>
  );
}
