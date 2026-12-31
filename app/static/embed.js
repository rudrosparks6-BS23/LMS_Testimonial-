/* Turns every <div data-testimonial-space="ID"> into an auto-sized iframe. */
(function () {
  var origin = new URL(document.currentScript.src).origin;

  function mount(holder) {
    if (holder.dataset.testimonialReady) return;
    holder.dataset.testimonialReady = '1';
    var frame = document.createElement('iframe');
    frame.src = origin + '/embed/' + encodeURIComponent(holder.dataset.testimonialSpace);
    frame.title = 'Testimonials';
    frame.loading = 'lazy';
    frame.style.cssText = 'width:100%;border:0;display:block;height:200px';
    window.addEventListener('message', function (event) {
      if (event.source === frame.contentWindow && event.origin === origin &&
          event.data && event.data.type === 'testimonial:height') {
        frame.style.height = event.data.height + 'px';
      }
    });
    holder.appendChild(frame);
  }

  function start() {
    document.querySelectorAll('[data-testimonial-space]').forEach(mount);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
  else start();
})();
