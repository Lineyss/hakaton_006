let allProducts = [];
let categories = [];
let priceChart = null;
let currentController = null;
let searchTimeout = null;
let selectedFile = null;
let tasksPollingInterval = null;

document.addEventListener('DOMContentLoaded', () => {
    loadCategories();
    loadProducts();
    loadTasks();
    startTasksPolling();
    setupDropZone();
});

async function apiCall(url, options = {}) {
    try {
        const response = await fetch(url, {
            headers: { 'Accept': 'application/json' },
            ...options
        });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        return await response.json();
    } catch (error) {
        console.error('API Error:', error);
        throw error;
    }
}

async function loadCategories() {
    try {
        categories = await apiCall('/api/categories');
        const select = document.getElementById('category-filter');
        select.innerHTML = '<option value="">Все категории</option>';
        categories.forEach(cat => {
            const option = document.createElement('option');
            option.value = cat.name;
            option.textContent = cat.name;
            select.appendChild(option);
        });
    } catch (error) {
        console.error('Ошибка загрузки категорий:', error);
    }
}

async function loadProducts() {
    if (currentController) {
        currentController.abort();
    }
    currentController = new AbortController();

    try {
        const params = new URLSearchParams();
        const search = document.getElementById('search-input').value;
        const category = document.getElementById('category-filter').value;

        if (search) params.set('search', search);
        if (category) params.set('category', category);

        const url = `/api/products?${params}`;
        allProducts = await apiCall(url);
        renderProducts(allProducts);
    } catch (error) {
        if (error.name !== 'AbortError') {
            console.error('Ошибка загрузки товаров:', error);
        }
    }
}

function renderProducts(products) {
    const container = document.getElementById('products-container');
    const emptyState = document.getElementById('empty-state');

    if (!container || !emptyState) return;

    if (products.length === 0) {
        container.innerHTML = '';
        emptyState.style.display = 'flex';
        return;
    }

    emptyState.style.display = 'none';
    container.innerHTML = products.map(product => `
        <div class="product-card" onclick="openProductModal(${product.id})">
            <div class="product-name">${escapeHtml(product.name)}</div>
            ${product.price !== null
                ? `<div class="product-price">
                        ${product.price.toLocaleString('ru-RU')} ₽
                        ${product.old_price ? `<span class="product-old-price">${product.old_price.toLocaleString('ru-RU')} ₽</span>` : ''}
                   </div>`
                : `<div class="product-no-price">Цена не указана</div>`
            }
            <div class="product-meta">
                ${product.category ? `<span class="meta-tag">${escapeHtml(product.category)}</span>` : ''}
                ${product.brand ? `<span class="meta-tag">${escapeHtml(product.brand)}</span>` : ''}
                ${product.matched_master ? `<span class="meta-tag matched">✓ ${product.matched_master.score ? product.matched_master.score.toFixed(1) + '%' : ''}</span>` : ''}
            </div>
        </div>
    `).join('');
}

function filterProducts() {
    loadProducts();
}

function debouncedSearch() {
    clearTimeout(searchTimeout);
    searchTimeout = setTimeout(() => {
        loadProducts();
    }, 300);
}

function setupDropZone() {
    const dropZone = document.getElementById('drop-zone');
    
    dropZone.addEventListener('dragover', (e) => {
        e.preventDefault();
        dropZone.classList.add('drag-over');
    });
    
    dropZone.addEventListener('dragleave', () => {
        dropZone.classList.remove('drag-over');
    });
    
    dropZone.addEventListener('drop', (e) => {
        e.preventDefault();
        dropZone.classList.remove('drag-over');
        const files = e.dataTransfer.files;
        if (files.length > 0 && files[0].name.endsWith('.html')) {
            handleFile(files[0]);
        }
    });
}

function openLoadDataModal() {
    document.getElementById('load-data-modal').classList.add('active');
    document.body.style.overflow = 'hidden';
}

function closeLoadDataModal(event) {
    if (event && event.target !== event.currentTarget) return;
    document.getElementById('load-data-modal').classList.remove('active');
    document.body.style.overflow = '';
    stopTasksPolling();
}

function switchTab(tabName) {
    document.querySelectorAll('.tab-btn').forEach(btn => btn.classList.remove('active'));
    document.querySelectorAll('.tab-panel').forEach(panel => panel.classList.remove('active'));
    
    document.querySelector(`.tab-btn[data-tab="${tabName}"]`).classList.add('active');
    document.getElementById(`tab-${tabName}`).classList.add('active');
    
    if (tabName === 'wb-url') {
        const urlInput = document.getElementById('wb-url-input');
        if (urlInput) {
            urlInput.addEventListener('input', validateWbUrl);
        }
    }
    
    if (tabName === 'ozon-url') {
        const urlInput = document.getElementById('ozon-url-input');
        if (urlInput) {
            urlInput.addEventListener('input', validateOzonUrl);
        }
    }
}

function validateWbUrl() {
    const urlInput = document.getElementById('wb-url-input');
    const scanBtn = document.getElementById('start-wb-scan-btn');
    const url = urlInput.value.trim();
    
    const wbPattern = /^https?:\/\/(www\.)?wildberries\.ru\//;
    scanBtn.disabled = !wbPattern.test(url);
}

function validateOzonUrl() {
    const urlInput = document.getElementById('ozon-url-input');
    const maxPagesInput = document.getElementById('ozon-max-pages');
    const maxProductsInput = document.getElementById('ozon-max-products');
    const scanBtn = document.getElementById('start-ozon-scan-btn');
    const url = urlInput.value.trim();
    
    const ozonPattern = /^https?:\/\/(www\.)?ozon\./;
    scanBtn.disabled = !ozonPattern.test(url);
    
    if (maxPagesInput) {
        maxPagesInput.addEventListener('input', () => validateOzonUrl());
    }
    if (maxProductsInput) {
        maxProductsInput.addEventListener('input', () => validateOzonUrl());
    }
}

async function startOzonScan() {
    const urlInput = document.getElementById('ozon-url-input');
    const maxPagesInput = document.getElementById('ozon-max-pages');
    const maxProductsInput = document.getElementById('ozon-max-products');
    const scanBtn = document.getElementById('start-ozon-scan-btn');
    
    const url = urlInput.value.trim();
    const maxPages = parseInt(maxPagesInput.value) || 1;
    const maxProducts = parseInt(maxProductsInput.value) || 10;
    
    const ozonPattern = /^https?:\/\/(www\.)?ozon\./;
    if (!url || !ozonPattern.test(url)) {
        showToast(false, 'Неверный URL', 'Введите корректный адрес Ozon');
        return;
    }
    
    stopTasksPolling();
    closeLoadDataModal();
    scanBtn.disabled = true;
    scanBtn.style.display = 'none';
    
    try {
        const result = await apiCall('/api/scan/ozon', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                url: url,
                max_pages: maxPages,
                max_products: maxProducts,
            }),
        });
        
        await loadProducts();
        await loadTasks();
        
        const stats = result.stats;
        showToast(true, 'Сканирование Ozon завершено', 
            `Найдено товаров: ${stats.total_offers}, Сопоставлено: ${stats.matched}, Создано новых: ${stats.new_masters}`);
        
        urlInput.value = '';
        scanBtn.disabled = false;
        scanBtn.style.display = 'flex';
        startTasksPolling();
        
    } catch (error) {
        console.error('Ошибка сканирования Ozon:', error);
        showToast(false, 'Ошибка сканирования', error.message || 'Неизвестная ошибка');
        scanBtn.disabled = false;
        scanBtn.style.display = 'flex';
        startTasksPolling();
    }
}

function handleFileSelect(event) {
    const file = event.target.files[0];
    if (file) handleFile(file);
}

function handleFile(file) {
    selectedFile = file;
    
    document.getElementById('selected-filename').textContent = file.name;
    document.getElementById('file-info').style.display = 'flex';
    document.getElementById('drop-zone').style.display = 'none';
    document.getElementById('start-scan-btn').disabled = false;
}

function removeFile() {
    selectedFile = null;
    document.getElementById('file-info').style.display = 'none';
    document.getElementById('drop-zone').style.display = 'flex';
    document.getElementById('start-scan-btn').disabled = true;
    document.getElementById('file-input').value = '';
}

async function startScan() {
    if (!selectedFile) return;
    
    const scanBtn = document.getElementById('start-scan-btn');
    const fileInfo = document.getElementById('file-info');
    
    stopTasksPolling();
    closeLoadDataModal();
    
    try {
        const formData = new FormData();
        formData.append('file', selectedFile);
        
        await fetch('/api/upload', { method: 'POST', body: formData });
        
        const result = await apiCall('/api/scan', { method: 'POST' });
        
        await loadProducts();
        removeFile();
        
        const stats = result.stats;
        showToast(true, 'Сканирование завершено', 
            `Найдено товаров: ${stats.total_offers}, Сопоставлено: ${stats.matched}, Создано новых: ${stats.new_masters}`);
        
        startTasksPolling();
        
    } catch (error) {
        console.error('Ошибка сканирования:', error);
        showToast(false, 'Ошибка сканирования', error.message || 'Неизвестная ошибка');
        scanBtn.style.display = 'flex';
        startTasksPolling();
    }
}

function showToast(success, title, message) {
    const toast = document.getElementById('result-toast');
    const icon = toast.querySelector('.toast-icon');
    const titleEl = toast.querySelector('.toast-title');
    const messageEl = toast.querySelector('.toast-message');
    
    toast.style.display = 'flex';
    toast.className = `toast ${success ? 'toast-success' : 'toast-error'}`;
    icon.textContent = success ? '✓' : '✗';
    titleEl.textContent = title;
    messageEl.textContent = message;
    
    setTimeout(() => {
        hideToast();
    }, 8000);
}

function hideToast() {
    document.getElementById('result-toast').style.display = 'none';
}

async function openProductModal(productId) {
    try {
        const product = allProducts.find(p => p.id === productId);
        if (!product) return;

        document.getElementById('modal-product-name').textContent = product.name;
        document.getElementById('modal-category').textContent = product.category || '';
        document.getElementById('modal-brand').textContent = product.brand || '';
        document.getElementById('modal-model').textContent = product.model || '';

        const priceEl = document.getElementById('modal-price');
        if (product.price !== null) {
            priceEl.textContent = product.price.toLocaleString('ru-RU') + ' ₽';
        } else {
            priceEl.textContent = 'Не указана';
        }

        renderAttributes(product.attributes);
        await loadFoundProducts(productId);

        document.getElementById('product-modal').classList.add('active');
        document.body.style.overflow = 'hidden';
    } catch (error) {
        console.error('Ошибка загрузки деталей:', error);
    }
}

function renderAttributes(attrs) {
    const container = document.getElementById('modal-attributes');

    if (!attrs || Object.keys(attrs).length === 0) {
        container.innerHTML = '';
        return;
    }

    const filtered = Object.entries(attrs)
        .filter(([key]) => !['category', 'brand', 'images'].includes(key))
        .slice(0, 8);

    if (filtered.length === 0) {
        container.innerHTML = '';
        return;
    }

    container.innerHTML = `
        <h3>Характеристики</h3>
        <div class="attributes-grid">
            ${filtered.map(([key, value]) => {
                let displayValue = value;
                if (typeof value === 'object') {
                    displayValue = JSON.stringify(value);
                } else {
                    displayValue = String(value);
                }
                return `
                    <div class="attribute-item">
                        <span class="attribute-key">${formatAttributeName(key)}</span>
                        <span class="attribute-value">${escapeHtml(displayValue)}</span>
                    </div>
                `;
            }).join('')}
        </div>
    `;
}

async function loadFoundProducts(productId) {
    try {
        const found = await apiCall(`/api/products/${productId}/found-products`);

        if (found.length === 0) {
            document.getElementById('modal-found-products').innerHTML = '<p>Нет данных о ценах</p>';
            return;
        }

        renderPriceChart(found);

        const datesMap = {};
        found.forEach(fp => {
            const dateStr = fp.collected_at ? new Date(fp.collected_at).toLocaleString('ru-RU') : 'Неизвестно';
            if (!datesMap[dateStr]) datesMap[dateStr] = [];
            datesMap[dateStr].push(fp);
        });

        const dates = Object.keys(datesMap);
        const container = document.getElementById('modal-found-products');
        let html = '<h3>История цен по источникам</h3>';

        html += '<div class="date-tabs">';
        dates.forEach((date, i) => {
            html += `<button class="date-tab ${i === 0 ? 'active' : ''}" onclick="showDateProducts(${productId}, '${date}')">${date}</button>`;
        });
        html += '</div>';

        html += '<div class="date-products-container">';
        dates.forEach((date, i) => {
            html += `<div class="date-products ${i === 0 ? 'active' : ''}" data-date="${date}">`;
            html += '<div class="price-history-list">';
            datesMap[date].forEach(fp => {
                html += `
                    <div class="price-history-item">
                        <span class="history-date">${fp.collected_at ? new Date(fp.collected_at).toLocaleString('ru-RU') : '-'}</span>
                        <span class="history-source">${escapeHtml(fp.source_name)}</span>
                        <span class="history-price">${fp.price ? fp.price.toLocaleString('ru-RU') + ' ₽' : '-'}</span>
                        ${fp.old_price ? `<span class="history-old-price">${fp.old_price.toLocaleString('ru-RU')} ₽</span>` : ''}
                    </div>
                `;
            });
            html += '</div></div>';
        });
        html += '</div>';

        container.innerHTML = html;
    } catch (error) {
        console.error('Ошибка загрузки найденных товаров:', error);
    }
}

function showDateProducts(productId, date) {
    document.querySelectorAll('.date-tab').forEach(tab => tab.classList.remove('active'));
    event.target.classList.add('active');

    document.querySelectorAll('.date-products').forEach(container => {
        container.classList.toggle('active', container.dataset.date === date);
    });
}

function renderPriceChart(foundProducts) {
    if (priceChart) {
        priceChart.destroy();
    }

    const ctx = document.getElementById('price-chart');
    if (!ctx) return;

    const sorted = [...foundProducts].sort((a, b) => 
        new Date(a.collected_at) - new Date(b.collected_at)
    );

    const labels = sorted.map(fp => 
        fp.collected_at ? new Date(fp.collected_at).toLocaleDateString('ru-RU') : '-'
    );
    const prices = sorted.map(fp => fp.price);
    const oldPrices = sorted.map(fp => fp.old_price);

    priceChart = new Chart(ctx.getContext('2d'), {
        type: 'line',
        data: {
            labels: labels,
            datasets: [
                {
                    label: 'Цена',
                    data: prices,
                    borderColor: '#3fb950',
                    backgroundColor: 'rgba(63, 185, 80, 0.1)',
                    borderWidth: 2,
                    fill: true,
                    tension: 0.3,
                    pointRadius: 4,
                    pointBackgroundColor: '#3fb950',
                },
                {
                    label: 'Старая цена',
                    data: oldPrices,
                    borderColor: '#f0883e',
                    backgroundColor: 'rgba(240, 136, 62, 0.1)',
                    borderWidth: 2,
                    borderDash: [5, 5],
                    fill: false,
                    tension: 0.3,
                    pointRadius: 3,
                    pointBackgroundColor: '#f0883e',
                }
            ]
        },
        options: {
            responsive: true,
            plugins: {
                legend: { labels: { color: '#8b949e' } }
            },
            scales: {
                x: {
                    ticks: { color: '#8b949e', maxTicksLimit: 10 },
                    grid: { color: '#30363d' }
                },
                y: {
                    ticks: { color: '#8b949e', callback: (value) => value + ' ₽' },
                    grid: { color: '#30363d' }
                }
            }
        }
    });
}

function closeModal(event) {
    if (event && event.target !== event.currentTarget) return;

    document.getElementById('product-modal').classList.remove('active');
    document.body.style.overflow = '';

    if (priceChart) {
        priceChart.destroy();
        priceChart = null;
    }
}

function escapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

function formatAttributeName(key) {
    return key
        .replace(/_/g, ' ')
        .replace(/spec_/g, 'Спецификация: ')
        .split(' ')
        .map(word => word.charAt(0).toUpperCase() + word.slice(1))
        .join(' ');
}

document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
        closeModal();
        closeLoadDataModal();
        closeTaskDetailModal();
    }
});

window.addEventListener('beforeunload', () => {
    stopTasksPolling();
});

async function loadTasks() {
    try {
        const tasks = await apiCall('/api/tasks?limit=10');
        renderTasks(tasks);
    } catch (error) {
        console.error('Ошибка загрузки задач:', error);
    }
}

function startTasksPolling() {
    tasksPollingInterval = setInterval(() => {
        loadTasks();
    }, 5000);
}

function stopTasksPolling() {
    if (tasksPollingInterval) {
        clearInterval(tasksPollingInterval);
        tasksPollingInterval = null;
    }
}

function renderTasks(tasks) {
    const container = document.getElementById('tasks-list');
    
    if (!tasks || tasks.length === 0) {
        container.innerHTML = '<div class="empty-tasks">Нет задач</div>';
        return;
    }

    container.innerHTML = tasks.map(task => {
        const date = task.created_at ? new Date(task.created_at).toLocaleString('ru-RU') : 'Неизвестно';
        let statusClass = 'failed';
        let statusText = 'Ошибка';
        
        if (task.status === 'completed') {
            statusClass = 'completed';
            statusText = 'Завершена';
        } else if (task.status === 'active') {
            statusClass = 'active';
            statusText = 'Активна';
        }
        
        return `
            <div class="task-item" onclick="openTaskDetail(${task.id})">
                <div class="task-item-header">
                    <span class="task-item-date">${date}</span>
                    <span class="task-status-badge ${statusClass}">${statusText}</span>
                </div>
                <div class="task-stats">
                    <div class="task-stat">
                        <span class="task-stat-value">${task.total_items || 0}</span> всего
                    </div>
                    <div class="task-stat">
                        <span class="task-stat-value">${task.total_matched || 0}</span> найдено
                    </div>
                    <div class="task-stat">
                        <span class="task-stat-value">${task.total_new_masters || 0}</span> новых
                    </div>
                </div>
            </div>
        `;
    }).join('');
}

async function openTaskDetail(taskId) {
    try {
        const task = await apiCall(`/api/tasks/${taskId}`);
        
        const date = task.created_at ? new Date(task.created_at).toLocaleString('ru-RU') : 'Неизвестно';
        const statusClass = task.status === 'completed' ? 'completed' : 'failed';
        const statusText = task.status === 'completed' ? 'Завершена' : 'Ошибка';
        
        document.getElementById('task-detail-title').textContent = `Задача #${task.id}`;
        
        const statusEl = document.getElementById('task-detail-status');
        statusEl.textContent = statusText;
        statusEl.className = `task-status task-status-${statusClass}`;
        
        document.getElementById('detail-total').textContent = task.total_items || 0;
        document.getElementById('detail-matched').textContent = task.total_matched || 0;
        document.getElementById('detail-new').textContent = task.total_new_masters || 0;
        
        const errorEl = document.getElementById('task-detail-error');
        const errorTextEl = document.getElementById('task-detail-error-text');
        
        if (task.error_message) {
            errorTextEl.textContent = task.error_message;
            errorEl.style.display = 'block';
        } else {
            errorEl.style.display = 'none';
        }
        
        document.getElementById('task-detail-modal').classList.add('active');
        document.body.style.overflow = 'hidden';
    } catch (error) {
        console.error('Ошибка загрузки деталей задачи:', error);
    }
}

function closeTaskDetailModal(event) {
    if (event && event.target !== event.currentTarget) return;
    document.getElementById('task-detail-modal').classList.remove('active');
    document.body.style.overflow = '';
}

function clearHistory() {
    if (confirm('Очистить историю задач?')) {
        const container = document.getElementById('tasks-list');
        container.innerHTML = '<div class="empty-tasks">Нет задач</div>';
        showToast(true, 'История очищена', 'Все задачи удалены');
    }
}
