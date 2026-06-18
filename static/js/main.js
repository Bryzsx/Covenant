(function () {
    'use strict';

    var canvas = document.getElementById('signature-pad');
    var ctx = canvas && canvas.getContext('2d');
    var nameInput = document.getElementById('name-input');
    var namePreview = document.getElementById('name-preview');
    var form = document.getElementById('covenant-form');
    var sigPlaceholder = document.getElementById('sig-placeholder');
    var sigError = document.getElementById('sig-error');
    var ministryError = document.getElementById('ministry-error');
    var submitBtn = document.getElementById('submit-btn');
    var successModalEl = document.getElementById('success-modal');
    var errorModalEl = document.getElementById('error-modal');
    var successName = document.getElementById('success-name');
    var downloadPdfBtn = document.getElementById('download-pdf-btn');
    var errorList = document.getElementById('error-list');
    var ministryHidden = document.getElementById('ministry-hidden');
    var ministryCheckboxes = document.querySelectorAll('.ministry-checkbox');
    var clearBtn = document.getElementById('clear-signature');
    var undoBtn = document.getElementById('undo-signature');

    if (!canvas || !ctx) return;

    var isDrawing = false;
    var lastX = 0;
    var lastY = 0;
    var strokes = [];
    var currentStroke = [];

    function resizeCanvas() {
        var container = canvas.parentElement;
        if (!container) return;
        var rect = container.getBoundingClientRect();
        var ratio = window.devicePixelRatio || 1;
        canvas.width = rect.width * ratio;
        canvas.height = rect.height * ratio;
        canvas.style.width = rect.width + 'px';
        canvas.style.height = rect.height + 'px';
        ctx.scale(ratio, ratio);
        ctx.lineCap = 'round';
        ctx.lineJoin = 'round';
        ctx.strokeStyle = '#1B1B3A';
        ctx.lineWidth = 2.5;
        redrawAll();
    }

    function getPos(e) {
        var rect = canvas.getBoundingClientRect();
        var clientX, clientY;
        if (e.touches) {
            clientX = e.touches[0].clientX;
            clientY = e.touches[0].clientY;
            e.preventDefault();
        } else {
            clientX = e.clientX;
            clientY = e.clientY;
        }
        return {
            x: (clientX - rect.left),
            y: (clientY - rect.top)
        };
    }

    function startDraw(e) {
        e.preventDefault();
        isDrawing = true;
        var pos = getPos(e);
        lastX = pos.x;
        lastY = pos.y;
        currentStroke = [{ x: lastX, y: lastY }];
        ctx.beginPath();
        ctx.moveTo(lastX, lastY);
        if (sigPlaceholder) sigPlaceholder.style.opacity = '0';
        if (sigError) sigError.style.display = 'none';
        canvas.parentElement.style.borderColor = '';
    }

    function draw(e) {
        if (!isDrawing) return;
        e.preventDefault();
        var pos = getPos(e);
        ctx.beginPath();
        ctx.moveTo(lastX, lastY);
        ctx.lineTo(pos.x, pos.y);
        ctx.stroke();
        currentStroke.push({ x: pos.x, y: pos.y });
        lastX = pos.x;
        lastY = pos.y;
    }

    function endDraw(e) {
        if (!isDrawing) return;
        isDrawing = false;
        if (currentStroke.length > 0) {
            strokes.push(currentStroke.slice());
            currentStroke = [];
        }
        if (e) e.preventDefault();
    }

    canvas.addEventListener('mousedown', startDraw);
    canvas.addEventListener('mousemove', draw);
    canvas.addEventListener('mouseup', endDraw);
    canvas.addEventListener('mouseleave', endDraw);

    canvas.addEventListener('touchstart', startDraw, { passive: false });
    canvas.addEventListener('touchmove', draw, { passive: false });
    canvas.addEventListener('touchend', endDraw, { passive: false });

    function redrawAll() {
        ctx.clearRect(0, 0, canvas.width, canvas.height);
        strokes.forEach(function (stroke) {
            if (stroke.length < 2) return;
            ctx.beginPath();
            ctx.moveTo(stroke[0].x, stroke[0].y);
            for (var i = 1; i < stroke.length; i++) {
                ctx.lineTo(stroke[i].x, stroke[i].y);
            }
            ctx.stroke();
        });
    }

    function clearSignature() {
        strokes = [];
        currentStroke = [];
        ctx.clearRect(0, 0, canvas.width, canvas.height);
        if (sigPlaceholder) sigPlaceholder.style.opacity = '1';
        if (sigError) sigError.style.display = 'none';
    }

    function undoSignature() {
        if (strokes.length > 0) {
            strokes.pop();
            redrawAll();
        }
        if (strokes.length === 0 && sigPlaceholder) {
            sigPlaceholder.style.opacity = '1';
        }
    }

    function isSignatureEmpty() {
        return strokes.length === 0;
    }

    function getSignatureDataURL() {
        var tempCanvas = document.createElement('canvas');
        tempCanvas.width = canvas.width;
        tempCanvas.height = canvas.height;
        var tempCtx = tempCanvas.getContext('2d');
        tempCtx.fillStyle = '#FFFFFF';
        tempCtx.fillRect(0, 0, tempCanvas.width, tempCanvas.height);
        tempCtx.scale(window.devicePixelRatio || 1, window.devicePixelRatio || 1);
        tempCtx.lineCap = 'round';
        tempCtx.lineJoin = 'round';
        tempCtx.strokeStyle = '#1B1B3A';
        tempCtx.lineWidth = 2.5;
        strokes.forEach(function (stroke) {
            if (stroke.length < 2) return;
            tempCtx.beginPath();
            tempCtx.moveTo(stroke[0].x, stroke[0].y);
            for (var i = 1; i < stroke.length; i++) {
                tempCtx.lineTo(stroke[i].x, stroke[i].y);
            }
            tempCtx.stroke();
        });
        return tempCanvas.toDataURL('image/png');
    }

    resizeCanvas();
    var resizeTimer;
    window.addEventListener('resize', function () {
        clearTimeout(resizeTimer);
        resizeTimer = setTimeout(function () {
            var container = canvas.parentElement;
            if (container) {
                var oldData = JSON.stringify(strokes);
                resizeCanvas();
                var newStrokes = JSON.parse(oldData);
                strokes = newStrokes;
                redrawAll();
            }
        }, 200);
    });

    if (clearBtn) {
        clearBtn.addEventListener('click', clearSignature);
    }
    if (undoBtn) {
        undoBtn.addEventListener('click', undoSignature);
    }

    if (nameInput && namePreview) {
        nameInput.addEventListener('input', function () {
            var name = this.value.trim() || '______________';
            namePreview.textContent = name;
            namePreview.classList.toggle('filled', !!this.value.trim());
        });
    }

    function getMinistryValue() {
        var checked = [];
        ministryCheckboxes.forEach(function (cb) {
            if (cb.checked) checked.push(cb.value);
        });
        if (checked.length === 2) return 'Both';
        if (checked.length === 1) return checked[0];
        return '';
    }

    function updateMinistryHidden() {
        if (ministryHidden) {
            ministryHidden.value = getMinistryValue();
        }
    }

    ministryCheckboxes.forEach(function (cb) {
        cb.addEventListener('change', function () {
            updateMinistryHidden();
        });
    });
    updateMinistryHidden();

    function validateForm() {
        var valid = true;

        if (!nameInput || !nameInput.value.trim()) {
            nameInput.classList.add('is-invalid');
            valid = false;
        } else {
            nameInput.classList.remove('is-invalid');
        }

        if (isSignatureEmpty()) {
            sigError.style.display = 'block';
            canvas.parentElement.style.borderColor = '#EF4444';
            valid = false;
        } else {
            sigError.style.display = 'none';
            canvas.parentElement.style.borderColor = '';
        }

        return valid;
    }

    if (form) {
        form.addEventListener('submit', function (e) {
            e.preventDefault();

            if (!validateForm()) return;

            submitBtn.disabled = true;
            submitBtn.innerHTML = '<span class="spinner-border spinner-border-sm me-2"></span> Submitting...';

            var formData = new FormData(form);
            formData.set('ministry', getMinistryValue());
            formData.append('signature', getSignatureDataURL());

            fetch('/sign', {
                method: 'POST',
                body: formData
            })
                .then(function (response) {
                    return response.json().then(function (data) {
                        return { status: response.status, data: data };
                    });
                })
                .then(function (result) {
                    if (result.status === 200 && result.data.success) {
                        successName.textContent = result.data.name;
                        if (downloadPdfBtn && result.data.id) {
                            downloadPdfBtn.href = '/download-covenant/' + result.data.id;
                        }
                        var modal = new bootstrap.Modal(successModalEl);
                        modal.show();

                        form.reset();
                        clearSignature();
                        namePreview.textContent = '______________';
                        namePreview.classList.remove('filled');
                        updateMinistryHidden();
                        ministryCheckboxes.forEach(function (cb) { cb.checked = false; });
                    } else {
                        showErrors(result.data.errors || ['An error occurred.']);
                    }
                })
                .catch(function () {
                    showErrors(['A network error occurred. Please check your connection and try again.']);
                })
                .finally(function () {
                    submitBtn.disabled = false;
                    submitBtn.innerHTML = '<i class="bi bi-pen"></i> Sign This Covenant';
                });
        });
    }

    function showErrors(errors) {
        if (!errorList) return;
        errorList.innerHTML = '';
        if (Array.isArray(errors)) {
            errors.forEach(function (msg) {
                var p = document.createElement('p');
                p.className = 'mb-1 small';
                p.innerHTML = '<i class="bi bi-x-circle me-1"></i> ' + msg;
                errorList.appendChild(p);
            });
        } else {
            errorList.innerHTML = '<p class="mb-1 small"><i class="bi bi-x-circle me-1"></i> ' + errors + '</p>';
        }
        var modal = new bootstrap.Modal(errorModalEl);
        modal.show();
    }

})();
