'use strict';
const airplane = document.getElementById('fly');

const flyspeed = 2; // Horizontal speed (pixels per frame)
const airplaneWidth = 600; // Width of the airplane image should match style in CSS

let posX = -airplaneWidth;

function moveAirplane() {
  const stopX = (window.innerWidth - airplaneWidth) / 4; // Stop position at the center of the screen
    posX += flyspeed;
    if (posX > stopX) {
        posX = stopX; // Stop at the center of the screen
        airplane.style.transform = `translateX(${posX}px)`;
        return; // Stop the animation
    }
    airplane.style.transform = `translateX(${posX}px)`;
    requestAnimationFrame(moveAirplane);
}
moveAirplane();

// text area 

const intro = document.getElementById('intro');
function enter() {
    intro.style.display = 'none';
    document.removeEventListener('click', enter);
    document.removeEventListener('keydown', enter);
}

document.addEventListener('click', enter);
document.addEventListener('keydown', enter);