'use strict';
/* Airplane animation (from test2): the plane flies in from the left
   and stops at a quarter of the free space. */
(function () {
  const wrap = document.getElementById('flyWrap');
  const home = document.getElementById('home');
  if (!wrap || !home) return;

  const flySpeed = 2;               // pixels per frame
  let posX = -wrap.offsetWidth;

  function moveAirplane() {
    const planeWidth = wrap.offsetWidth;
    const stopX = Math.max(0, (home.clientWidth - planeWidth) / 4);
    posX += flySpeed;
    if (posX > stopX) posX = stopX;
    wrap.style.transform = `translateX(${posX}px)`;
    if (posX < stopX) requestAnimationFrame(moveAirplane);
  }

  wrap.style.transform = `translateX(${posX}px)`;
  moveAirplane();
})();
