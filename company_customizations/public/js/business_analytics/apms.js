
window.ChuiAnalyticsAPMs = (function () {
    'use strict';

    const API = 'company_customizations.api.business_analytics.apms';
    const GROUPINGS = { Daily: 'daily', Weekly: 'weekly', Monthly: 'monthly' };

    const PAGE_SIZE = 20;

    let $main = null;
    let currentPage = 1;
    let currentFilters = {};
    let activeDimension = 'all';
    let latestRequest = 0;
    let apmData = null;
    let reportData = null;
    let reportPage = 1;
    let reportRequest = 0;
    let selectedApmName = '';

    let activeNetworkCategory = null;
    let networkPage = 1;

    const DIMENSIONS = ['all', 'source', 'destination'];

    const NETWORK_CATEGORIES = [
        {
            key: 'source_only',
            label: 'Source only',
            countKey: 'source_only',
            percentageKey: 'source_only_percentage'
        },
        {
            key: 'destination_only',
            label: 'Destination only',
            countKey: 'destination_only',
            percentageKey: 'destination_only_percentage'
        },
        {
            key: 'both',
            label: 'Both source and destination',
            countKey: 'both_source_and_destination',
            percentageKey: 'both_percentage'
        },
        {
            key: 'never_used',
            label: 'Never Utilised APMs',
            countKey: 'apms_never_used',
            percentageKey: 'never_used_percentage'
        }
    ];

    function escapeHtml(value) {
        return String(value ?? '').replace(/[&<>"']/g, function (char) {
            return {
                '&': '&amp;',
                '<': '&lt;',
                '>': '&gt;',
                '"': '&quot;',
                "'": '&#39;'
            }[char];
        });
    }

    function formatNumber(value) {
        return Number(value || 0).toLocaleString('en-KE');
    }

    function formatPercentage(value) {
        return Number(value || 0).toFixed(2) + '%';
    }

    function getNetworkCategoryLabel(category) {
        const item = NETWORK_CATEGORIES.find(
            row => row.key === category
        );

        if (category === 'all') return 'All APMs';
        if (category === 'either') return 'APMs with activity';

        return item ? item.label : 'APM inventory';
    }

    function getDimensionData() {
        if (!apmData) return {};

        const pagination = apmData.pagination || {};

        const key = activeDimension + '_apms';
        return { apms: apmData[key] || [], apmPagination: pagination[key] || {} };
    }

    function renderLoading() {
        $main.find('#chui-apms-content').html(`
            <div class="chui-view-heading">
                <div>
                    <h3>APM Network Analytics</h3>
                    <p>Loading APM network and activity data...</p>
                </div>
            </div>

            <div class="chui-apms-loading">
                <i class="fa fa-spinner fa-spin"></i>
                <span>Loading APM analytics...</span>
            </div>
        `);
    }

    function renderError(message) {
        $main.find('#chui-apms-content').html(`
            <div class="chui-view-heading">
                <div>
                    <h3>APM Network Analytics</h3>
                    <p>APM analytics could not be loaded.</p>
                </div>
            </div>

            <div class="chui-apms-error">
                <i class="fa fa-exclamation-circle"></i>
                <div>
                    <strong>Unable to load APM data</strong>
                    <p>${escapeHtml(message || 'An unexpected error occurred.')}</p>
                    <button type="button"
                            class="btn btn-default btn-sm"
                            data-action="refresh">
                        <i class="fa fa-refresh"></i> Try Again
                    </button>
                </div>
            </div>
        `);
    }

    // NETWORK UTILISATIOn
    function renderNetworkOverview() {
        const network = apmData.network || {};

        const totalParcels = Number(
            network.total_parcels_transacted || 0
        );

        const totalApms = Number(
            network.total_installed_apms || 0
        );

        const activeApms = Number(
            network.apms_used_either_role || 0
        );

        const inactiveApms = Number(
            network.apms_never_used || 0
        );

        const utilisation = Number(
            network.network_utilisation_percentage || 0
        );

        const categoryColors = {
            source_only: '#16865B',
            destination_only: '#3987CE',
            both: '#805AC7',
            never_used: '#AAB3BF'
        };

        const categoryLabels = {
            source_only: 'Source only',
            destination_only: 'Destination only',
            both: 'Both source and destination',
            never_used: 'No activity'
        };

        const categoryItems = NETWORK_CATEGORIES.map(item => {
            const count = Number(network[item.countKey] || 0);
            const percentage = Number(network[item.percentageKey] || 0);

            return {
                ...item,
                displayLabel: categoryLabels[item.key] || item.label,
                count,
                percentage,
                color: categoryColors[item.key] || '#AAB3BF'
            };
        });

        const distribution = categoryItems.map(item => `
            <button
                type="button"
                class="chui-apm-distribution-segment"
                style="
                    flex: ${Math.max(item.count, 0.01)};
                    background: ${item.color};
                "
                data-network-category="${item.key}"
                title="${escapeHtml(item.displayLabel)}: ${formatNumber(item.count)} (${formatPercentage(item.percentage)})"
                aria-label="View ${escapeHtml(item.displayLabel)} APMs">
            </button>
        `).join('');

        const categoryLegend = categoryItems.map(item => `
            <button
                type="button"
                class="chui-apm-distribution-item"
                data-network-category="${item.key}"
                title="View ${escapeHtml(item.displayLabel)} APMs">

                <span class="chui-apm-distribution-label">
                    <span
                        class="chui-apm-distribution-dot"
                        style="background:${item.color};">
                    </span>

                    ${escapeHtml(item.displayLabel)}
                </span>

                <strong>${formatNumber(item.count)}</strong>

                <small>${formatPercentage(item.percentage)}</small>
            </button>
        `).join('');

        return `
            <section class="chui-apm-network">

                <div class="chui-apm-network-summary">

                    <div class="chui-apm-summary-heading">
                        <div>
                            <h4>APM Network</h4>
                            <p>Network activity during the selected reporting period</p>
                        </div>

                        <span class="chui-apm-network-utilisation">
                            ${formatPercentage(utilisation)}
                            <small>Network activity</small>
                        </span>
                    </div>

                    <div class="chui-apm-summary-metrics">

                        <div class="chui-apm-summary-metric">
                            <span>Total parcels</span>
                            <strong>${formatNumber(totalParcels)}</strong>
                        </div>

                        <button
                            type="button"
                            class="chui-apm-summary-metric"
                            data-network-category="all"
                            title="View all APMs in the network">

                            <span>Total APMs</span>
                            <strong>${formatNumber(totalApms)}</strong>
                        </button>

                        <button
                            type="button"
                            class="chui-apm-summary-metric active"
                            data-network-category="either"
                            title="View APMs with source or destination activity">

                            <span>APMs with activity</span>
                            <strong>${formatNumber(activeApms)}</strong>
                            <small>${formatPercentage(utilisation)} of network</small>
                        </button>

                        <button
                            type="button"
                            class="chui-apm-summary-metric"
                            data-network-category="never_used"
                            title="View APMs with no activity in the selected period">

                            <span>APMs with no activity</span>
                            <strong>${formatNumber(inactiveApms)}</strong>
                            <small>${formatPercentage(network.never_used_percentage || 0)} of network</small>
                        </button>

                    </div>

                    <div class="chui-apm-distribution">

                        <div class="chui-apm-distribution-heading">
                            <strong>Network activity distribution</strong>
                            <span>${formatNumber(totalApms)} total APMs</span>
                        </div>

                        <div
                            class="chui-apm-distribution-bar"
                            role="group"
                            aria-label="APM network activity distribution">

                            ${distribution}

                        </div>

                        <div class="chui-apm-distribution-legend">
                            ${categoryLegend}
                        </div>

                    </div>

                </div>

            </section>
        `;
    }

    function renderNetworkInventory() {
        const rows = apmData.network_apms || [];
        const pagination =
            (apmData.pagination || {}).network_apms || {};

        const category = activeNetworkCategory || 'all';
        const label = getNetworkCategoryLabel(category);
        const total = Number(pagination.total || 0);
        const totalPages = Number(pagination.total_pages || 0);

        const network = apmData.network || {};

        const selectedCategory = NETWORK_CATEGORIES.find(
            item => item.key === category
        );

        const categoryPercentage = category === 'all'
            ? 100
            : category === 'either'
                ? Number(network.network_utilisation_percentage || 0)
                : selectedCategory
                    ? Number(network[selectedCategory.percentageKey] || 0)
                    : 0;

        const tableRows = rows.map((apm, index) => {
            const rank = ((networkPage - 1) * PAGE_SIZE) + index + 1;

            return `
                <tr>
                    <td>${formatNumber(rank)}</td>

                    <td>
                        <div class="chui-apm-name">
                            <strong>
                                ${escapeHtml(apm.apm_name || 'Name not recorded')}
                            </strong>
                            <small>${escapeHtml(apm.apm_code || '')}</small>
                        </div>
                    </td>

                    <td class="number">
                        ${formatNumber(apm.source_parcels)}
                    </td>

                    <td class="number">
                        ${formatNumber(apm.destination_parcels)}
                    </td>

                    <td class="number">
                        <strong>${formatNumber(apm.total_parcels)}</strong>
                    </td>
                </tr>
            `;
        }).join('');

        const table = rows.length
            ? `
                <div class="chui-apm-table-wrap">
                    <table class="chui-apm-network-table">
                        <thead>
                            <tr>
                                <th>#</th>
                                <th>APM / Location</th>
                                <th class="number"
                                    title="Parcels with this APM recorded as the source">
                                    Source parcels
                                </th>

                                <th class="number"
                                    title="Parcels with this APM recorded as the destination">
                                    Destination parcels
                                </th>

                                <th class="number"
                                    title="Distinct parcels recorded at this APM. A parcel appearing in both roles is counted once.">
                                    Total parcels
                                </th>
                            </tr>
                        </thead>
                        <tbody>${tableRows}</tbody>
                    </table>
                </div>
            `
            : `
                <div class="chui-apm-empty">
                    <i class="fa fa-map-marker"></i>
                    <h4>No APMs in this category</h4>
                    <p>No APMs match this category and the selected filters.</p>
                </div>
            `;

        const paginationHtml = totalPages > 1
            ? `
                <div class="chui-apm-pagination">
                    <div class="chui-apm-pagination-info">
                        APMs in category:
                        <strong>${formatNumber(total)}</strong>
                    </div>

                    <div class="chui-apm-pagination-controls">
                        <button type="button"
                                class="btn btn-default btn-sm"
                                data-network-page="${networkPage - 1}"
                                ${networkPage <= 1 ? 'disabled' : ''}>
                            <i class="fa fa-chevron-left"></i> Previous
                        </button>

                        <span>
                            Page <strong>${formatNumber(networkPage)}</strong>
                            of <strong>${formatNumber(totalPages)}</strong>
                        </span>

                        <button type="button"
                                class="btn btn-default btn-sm"
                                data-network-page="${networkPage + 1}"
                                ${networkPage >= totalPages ? 'disabled' : ''}>
                            Next <i class="fa fa-chevron-right"></i>
                        </button>
                    </div>
                </div>
            `
            : `
                <div class="chui-apm-pagination">
                    <div class="chui-apm-pagination-info">
                        APMs in category:
                        <strong>${formatNumber(total)}</strong>
                    </div>
                </div>
            `;

        return `
            <div class="chui-apm-network-list">

                <div class="chui-apm-network-list-heading">
                    <div>
                        <h4>${escapeHtml(label)}</h4>
                        <p>
                            ${formatNumber(total)} APMs
                            · ${formatPercentage(categoryPercentage)} of network inventory
                        </p>
                    </div>

                    <button type="button"
                            class="chui-apm-network-back"
                            data-action="back-network">
                        <i class="fa fa-arrow-left"></i>
                        Back to Network Overview
                    </button>
                </div>

                ${table}
                ${paginationHtml}

            </div>
        `;
    }

    // ACTIVITY DIMENSIONS
    function renderDimensionTabs() {
        return `
            <div class="chui-apm-dimension-switch">

                <button type="button"
                        class="${activeDimension === 'all' ? 'active' : ''}"
                        data-dimension="all">
                    <i class="fa fa-th-large"></i>
                    All APMs
                </button>

                <button type="button"
                        class="${activeDimension === 'source' ? 'active' : ''}"
                        data-dimension="source">
                    <i class="fa fa-upload"></i>
                    Source APMs
                </button>

                <button type="button"
                        class="${activeDimension === 'destination' ? 'active' : ''}"
                        data-dimension="destination">
                    <i class="fa fa-download"></i>
                    Destination APMs
                </button>

            </div>
        `;
    }

    
    function renderApmTable(apms) {
        if (!apms.length) {
            return `
                <div class="chui-apm-empty">
                    <i class="fa fa-map-marker"></i>
                    <h4>No ${getDimensionLabel().toLowerCase()} activity records</h4>
                    <p>No APM activity was found for the selected filters.</p>
                </div>
            `;
        }

        const rows = apms.map((apm, index) => {
            const rank = ((currentPage - 1) * PAGE_SIZE) + index + 1;
            const allDimension = activeDimension === 'all';

            return `
                <tr>
                    <td class="chui-apm-rank">
                        ${formatNumber(rank)}
                    </td>

                    <td>
                        <div class="chui-apm-name">
                            <strong>
                                ${escapeHtml(apm.apm_name || 'Name not recorded')}
                            </strong>
                            <small>
                                ${escapeHtml(apm.apm_code || '')}
                            </small>
                        </div>
                    </td>

                    ${allDimension ? `
                        <td class="text-right">
                            ${formatNumber(apm.source_parcels)}
                        </td>

                        <td class="text-right">
                            ${formatNumber(apm.destination_parcels)}
                        </td>
                    ` : ''}

                    <td class="text-right chui-apm-parcel-count">
                        <strong>${formatNumber(apm.total_parcels)}</strong>
                    </td>

                    <td class="text-right">
                        ${formatNumber(apm.unique_merchants)}
                    </td>

                    <td class="text-right">
                        ${formatNumber(apm.b2c_parcels)}
                    </td>

                    <td class="text-right">
                        ${formatNumber(apm.c2c_parcels)}
                    </td>

                    <td class="chui-apm-action-cell">
                        <button type="button"
                                class="chui-apm-text-link"
                                data-apm-filter="${escapeHtml(apm.apm_code)}"
                                data-location-id="${escapeHtml(apm.location_id)}"
                                data-apm-name="${escapeHtml(apm.apm_name)}"
                                title="View merchants using this APM">
                            View merchants
                            <i class="fa fa-angle-right"></i>
                        </button>
                    </td>
                </tr>
            `;
        }).join('');

        return `
            <div class="chui-apm-table-wrap">
                <table class="chui-apm-table">
                    <thead>
                        <tr>
                            <th>#</th>
                            <th>APM / Location</th>

                            ${activeDimension === 'all' ? `
                                <th class="text-right"
                                    title="Parcels with this APM recorded as the source">
                                    Source parcels
                                </th>

                                <th class="text-right"
                                    title="Parcels with this APM recorded as the destination">
                                    Destination parcels
                                </th>
                            ` : ''}

                            <th class="text-right">
                                Parcels
                                <i class="fa fa-sort-amount-desc"></i>
                            </th>

                            <th class="text-right">Merchants</th>
                            <th class="text-right">B2C</th>
                            <th class="text-right">C2C</th>
                            <th></th>
                        </tr>
                    </thead>

                    <tbody>${rows}</tbody>
                </table>
            </div>
        `;
    }

    
    function renderMerchantTable(merchants) {
        const grouped = reportArgs().group_by !== 'whole_range';
        if (!merchants.length) {
            return `
                <div class="chui-apm-empty compact">
                    <i class="fa fa-building-o"></i>
                    <h4>No merchant concentration records</h4>
                    <p>No merchant activity was found for this selection.</p>
                </div>
            `;
        }

        const rows = merchants.map((row, index) => `
            <tr>
                ${grouped ? `<td>${escapeHtml(row.period_start)}</td>` : ''}
                <td>
                    <div class="chui-apm-name">
                        <strong>
                            ${escapeHtml(row.apm_name || 'Name not recorded')}
                        </strong>
                        <small>${escapeHtml(row.apm_code || '')}</small>
                    </div>
                </td>

                <td>
                    <div class="chui-apm-name">
                        <strong>
                            ${escapeHtml(row.merchant_name || row.merchant || 'Unknown')}
                        </strong>
                        <small>${escapeHtml(row.merchant || '')}</small>
                    </div>
                </td>

                <td class="text-right">
                    <button type="button" class="chui-apm-text-link" data-parcel-row="${index}"
                            aria-label="View ${formatNumber(row.total_parcels)} matching parcels">
                        ${formatNumber(row.total_parcels)}
                    </button>
                </td>

                <td class="text-right">
                    ${formatNumber(row.b2c_parcels)}
                </td>

                <td class="text-right">
                    ${formatNumber(row.c2c_parcels)}
                </td>

                <td class="text-right">
                    <strong>
                        ${formatPercentage(row.apm_volume_share_percentage)}
                    </strong>
                </td>

            </tr>
        `).join('');

        return `
            <div class="chui-apm-table-wrap">
                <table class="chui-apm-table">
                    <thead>
                        <tr>
                            ${grouped ? '<th>Period starting</th>' : ''}
                            <th>APM / Location</th>
                            <th>Merchant</th>
                            <th class="text-right">Parcels</th>
                            <th class="text-right">B2C</th>
                            <th class="text-right">C2C</th>
                            <th class="text-right">Share of APM</th>
                        </tr>
                    </thead>

                    <tbody>${rows}</tbody>
                </table>
            </div>
        `;
    }

    function reportArgs() {
        const { group_by, ...filters } = currentFilters;
        return { filters, dimension: activeDimension, group_by: GROUPINGS[group_by] || 'whole_range' };
    }

    function downloadReport(args) {
        const form = open_url_post(frappe.request.url, { ...args, cmd: API + '.export_apm_activity' });
        if (form) form.remove();
    }

    function reportPagination({ page, has_next }) {
        if (page === 1 && !has_next) return '';
        return `
            <div class="chui-apm-pagination">
                <div class="chui-apm-pagination-controls">
                    <button type="button" class="btn btn-default btn-sm"
                            data-report-page="${page - 1}" ${page === 1 ? 'disabled' : ''}>Previous</button>
                    <span>Page ${formatNumber(page)}</span>
                    <button type="button" class="btn btn-default btn-sm"
                            data-report-page="${page + 1}" ${has_next ? '' : 'disabled'}>Next</button>
                </div>
            </div>
        `;
    }

    function merchantReportSection() {
        return `
            <div class="chui-apm-section-heading">
                <h4>Merchant activity</h4>
                <button type="button" class="btn btn-default btn-sm" data-action="export-apm-report">
                    Export merchant activity
                </button>
            </div>
            <div data-apm-report aria-live="polite"></div>
        `;
    }

    function renderReport() {
        const $report = $main.find('[data-apm-report]');
        if (!reportData) {
            $report.text('Loading merchant activity…');
        } else if (reportData.error) {
            $report.html(`<p>Unable to load merchant activity.</p>
                <button type="button" class="btn btn-default btn-sm" data-action="retry-report">Retry</button>`);
        } else {
            $report.html(renderMerchantTable(reportData.rows) + reportPagination(reportData));
        }
    }

    function loadReport() {
        const request = ++reportRequest;
        reportData = null;
        renderReport();
        frappe.call({
            method: API + '.get_apm_activity',
            args: { ...reportArgs(), page: reportPage, page_size: PAGE_SIZE },
            callback(response) {
                if (request !== reportRequest || !isActive()) return;
                reportData = response.message || { error: true };
                renderReport();
            },
            error() {
                if (request !== reportRequest || !isActive()) return;
                reportData = { error: true };
                renderReport();
            }
        });
    }

    function openParcels(row) {
        if (!row) return;
        const args = reportArgs();
        args.filters = { ...args.filters, apm: row.apm_code, merchant: row.merchant };
        args.report = 'parcels';
        if (row.period_start) args.period_start = row.period_start;

        const dialog = new frappe.ui.Dialog({
            title: 'Matching parcels',
            size: 'large',
            fields: [{ fieldname: 'parcels', fieldtype: 'HTML' }],
            primary_action_label: 'Export parcels',
            primary_action: () => downloadReport(args)
        });
        const $body = dialog.fields_dict.parcels.$wrapper;

        function loadParcels(page) {
            $body.text('Loading parcels…');
            frappe.call({
                method: API + '.get_apm_activity',
                args: { ...args, page, page_size: PAGE_SIZE },
                callback({ message: result }) {
                    if (!result) {
                        $body.text('Unable to load parcels.');
                        return;
                    }
                    const rows = result.rows.map(parcel => `
                        <tr>
                            <td>${escapeHtml(parcel.parcel_name)}</td>
                            <td>${escapeHtml(parcel.creation)}</td>
                            <td>${escapeHtml(parcel.parcel_type)}</td>
                            <td>${escapeHtml(parcel.last_status)}</td>
                            <td>${escapeHtml(parcel.apm_role)}</td>
                        </tr>
                    `).join('');
                    $body.html(`
                        <p>${escapeHtml(row.apm_name || row.apm_code)} ·
                           ${escapeHtml(row.merchant_name || row.merchant)}
                           ${row.period_start ? ' · ' + escapeHtml(row.period_start) : ''}</p>
                        ${rows ? `
                            <div class="chui-apm-table-wrap">
                                <table class="chui-apm-table">
                                    <thead>
                                        <tr><th>Parcel ID</th><th>Created</th><th>Type</th><th>Status</th><th>APM role</th></tr>
                                    </thead>
                                    <tbody>${rows}</tbody>
                                </table>
                            </div>
                        ` : '<p>No parcels match this selection.</p>'}
                        ${reportPagination(result)}
                    `);
                },
                error() {
                    $body.html(`<p>Unable to load parcels.</p>
                        <button type="button" class="btn btn-default btn-sm" data-report-page="${page}">Retry</button>`);
                }
            });
        }

        $body.on('click', '[data-report-page]', function () {
            if (!this.disabled) loadParcels(Number(this.dataset.reportPage));
        });
        dialog.show();
        loadParcels(1);
    }

    function renderPagination(data) {
        const page = Number(
            (apmData.pagination || {}).page || currentPage
        );

        const pagination = data.apmPagination;

        const totalPages = Number(pagination.total_pages || 0);
        const total = Number(pagination.total || 0);

        if (totalPages <= 1) {
            return `
                <div class="chui-apm-pagination">
                    <div class="chui-apm-pagination-info">
                        APM activity records
                        : <strong>${formatNumber(total)}</strong>
                    </div>
                </div>
            `;
        }

        return `
            <div class="chui-apm-pagination">
                <div class="chui-apm-pagination-info">
                    Total APMs
                    : <strong>${formatNumber(total)}</strong>
                </div>

                <div class="chui-apm-pagination-controls">
                    <button type="button"
                            class="btn btn-default btn-sm"
                            data-page="${page - 1}"
                            ${page <= 1 ? 'disabled' : ''}>
                        <i class="fa fa-chevron-left"></i> Previous
                    </button>

                    <span>
                        Page <strong>${formatNumber(page)}</strong>
                        of <strong>${formatNumber(totalPages)}</strong>
                    </span>

                    <button type="button"
                            class="btn btn-default btn-sm"
                            data-page="${page + 1}"
                            ${page >= totalPages ? 'disabled' : ''}>
                        Next <i class="fa fa-chevron-right"></i>
                    </button>
                </div>
            </div>
        `;
    }

    // MAIN RENDER
    function render() {
        const selectedApm = currentFilters.apm;
        const $content = $main.find('#chui-apms-content');

        if (selectedApm) {
            $content.html(`
                <div class="chui-view-heading chui-apm-drilldown-heading">
                    <div>
                        <h3>${escapeHtml(selectedApmName || selectedApm)}</h3>
                        ${selectedApmName ? `<p>${escapeHtml(selectedApm)}</p>` : ''}
                    </div>
                    <button type="button" class="btn btn-default btn-sm" data-action="back-apm">
                        <i class="fa fa-arrow-left"></i> Back to APM Overview
                    </button>
                </div>
                ${renderDimensionTabs()}
                ${merchantReportSection()}
            `);
            return;
        }

        if (!apmData) {
            renderLoading();
            return;
        }
        const data = getDimensionData();

        // Installed APM inventory category view.
        if (activeNetworkCategory) {
            $content.html(renderNetworkInventory());
            return;
        }

        // Main APM overview.
        const activityDescription = activeDimension === 'all'
            ? 'Parcel activity recorded across source and destination APMs.'
            : activeDimension === 'source'
                ? 'Locations where parcels are sent from.'
                : 'Locations where parcels are delivered.';

        const rankingHeading = activeDimension === 'all'
            ? 'Most Active APMs'
            : activeDimension === 'source'
                ? 'Most Used Source APMs'
                : 'Most Used Destination APMs';

        $content.html(`
            ${renderNetworkOverview()}

            <div class="chui-apm-ranking-section">

                <div class="chui-apm-ranking-heading">
                    <div>
                        <h4>APM Activity</h4>
                        <p>${activityDescription}</p>
                    </div>

                    <span class="chui-apm-page-size">
                        ${formatNumber(
                            apmData.pagination.page_size || PAGE_SIZE
                        )}
                        per page
                    </span>
                </div>

                ${renderDimensionTabs()}

                <div class="chui-apm-ranking-subheading">
                    <strong>${rankingHeading}</strong>
                    <span>Ranked by parcel volume</span>
                </div>

                ${renderApmTable(data.apms)}

                ${renderPagination(data)}

            </div>

            ${merchantReportSection()}

            <div class="chui-apm-generated">
                <span>
                    <i class="fa fa-clock-o"></i>
                    Generated:
                    ${escapeHtml(apmData.generated_at || 'Not available')}
                </span>

                <span>
                    Rankings include recognised APM locations and physical parcels.
                </span>
            </div>
        `);
    }

    // API LOAD

    function isActive() {
        return $main.find('.chui-tab.active[data-view="apms"]').length > 0;
    }

    function resetReport() {
        reportRequest += 1;
        reportPage = 1;
        reportData = null;
    }

    function load(showLoading) {
        const requestId = ++latestRequest;

        if (currentFilters.apm) {
            render();
            loadReport();
            return;
        }

        if (showLoading || !apmData) {
            renderLoading();
        }

        frappe.call({
            method: API + '.get_apms',
            args: {
                filters: reportArgs().filters,
                page: activeNetworkCategory ? networkPage : currentPage,
                page_size: PAGE_SIZE,
                usage_category: activeNetworkCategory || null,
                include_merchant_concentration: 0
            },
            freeze: false,

            callback: function (response) {
                if (requestId !== latestRequest || !isActive()) return;

                const result = response.message;

                if (!result || !result.success) {
                    renderError(
                        'The server returned an invalid analytics response.'
                    );
                    return;
                }

                apmData = result;

                if (activeNetworkCategory) {
                    networkPage = Number(
                        result.pagination.page || networkPage
                    );
                } else {
                    currentPage = Number(
                        result.pagination.page || currentPage
                    );
                }

                render();
                if (!activeNetworkCategory) {
                    if (reportData) renderReport();
                    else loadReport();
                }
            },

            error: function (error) {
                if (requestId !== latestRequest || !isActive()) return;

                console.error('APM analytics error:', error);

                renderError(
                    error && error.message
                        ? error.message
                        : 'Please check your connection and try again.'
                );
            }
        });
    }
    // EVENTS

    function bindEvents() {
        $main.off('.chuiAPMs');

        // Refresh.
        $main.on(
            'click.chuiAPMs',
            '#chui-apms-content [data-action="refresh"]',
            function () {
                load(true);
            }
        );

        // Open an installed APM inventory category.
        $main.on(
            'click.chuiAPMs',
            '#chui-apms-content [data-network-category]',
            function () {
                const category = $(this).attr('data-network-category');

                const validCategories = [
                    'all',
                    'either',
                    'never_used',
                    'source_only',
                    'destination_only',
                    'both'
                ];

                if (!validCategories.includes(category)) return;

                activeNetworkCategory = category;
                networkPage = 1;

                load(true);
            }
        );

        // Return from inventory list to network overview.
        $main.on(
            'click.chuiAPMs',
            '#chui-apms-content [data-action="back-network"]',
            function () {
                activeNetworkCategory = null;
                networkPage = 1;
                currentPage = 1;

                load(true);
            }
        );

        // Network inventory pagination.
        $main.on(
            'click.chuiAPMs',
            '#chui-apms-content [data-network-page]',
            function () {
                const nextPage = Number(
                    $(this).attr('data-network-page')
                );

                if (!nextPage || nextPage === networkPage) return;
                if ($(this).prop('disabled')) return;

                networkPage = nextPage;
                load(true);
            }
        );

        // Activity dimension tabs.
        $main.on(
            'click.chuiAPMs',
            '#chui-apms-content [data-dimension]',
            function () {
                const dimension = $(this).attr('data-dimension');

                if (!DIMENSIONS.includes(dimension)) return;

                activeDimension = dimension;
                resetReport();
                currentPage = 1;
                activeNetworkCategory = null;
                networkPage = 1;

                load(true);
            }
        );

        // Activity table pagination.
        $main.on(
            'click.chuiAPMs',
            '#chui-apms-content [data-page]',
            function () {
                const nextPage = Number(
                    $(this).attr('data-page')
                );

                if (!nextPage || nextPage === currentPage) return;
                if ($(this).prop('disabled')) return;

                currentPage = nextPage;
                load(true);
            }
        );

        // Open merchant drilldown for an APM.
        $main.on(
            'click.chuiAPMs',
            '#chui-apms-content [data-apm-filter]',
            function () {
                const apmCode = $(this).attr('data-apm-filter');

                if (!apmCode) return;

                currentFilters = Object.assign({}, currentFilters, {
                    apm: apmCode
                });

                selectedApmName = $(this).attr('data-apm-name');
                $main.trigger('chui:apm-selected', [$(this).attr('data-location-id')]);
                resetReport();
                currentPage = 1;
                load(true);
            }
        );

        // Return from merchant drilldown.
        $main.on(
            'click.chuiAPMs',
            '#chui-apms-content [data-action="back-apm"]',
            function () {
                currentFilters = Object.assign({}, currentFilters);
                delete currentFilters.apm;
                selectedApmName = '';
                $main.trigger('chui:apm-selected', ['']);
                resetReport();

                currentPage = 1;
                activeNetworkCategory = null;
                networkPage = 1;

                load(true);
            }
        );

        $main.on('click.chuiAPMs', '[data-action="export-apm-report"]', () => downloadReport(reportArgs()));
        $main.on('click.chuiAPMs', '[data-action="retry-report"]', loadReport);
        $main.on('click.chuiAPMs', '#chui-apms-content [data-apm-report] [data-report-page]', function () {
            if (this.disabled) return;
            reportPage = Number(this.dataset.reportPage);
            loadReport();
        });
        $main.on('click.chuiAPMs', '[data-parcel-row]', function () {
            openParcels(reportData?.rows?.[Number(this.dataset.parcelRow)]);
        });
    }
    // INITIALISATION AND FILTERS

    function init(main) {
        $main = main;
        bindEvents();
    }

    function setFilters(filters) {
        if (currentFilters.apm !== filters?.apm) selectedApmName = '';
        currentFilters = Object.assign({}, filters || {});
        resetReport();

        activeNetworkCategory = null;
        networkPage = 1;
        currentPage = 1;

        load(true);
    }

    return {
        init: init,

        render: function () {
            resetReport();
            load(true);
        },

        refresh: function () {
            resetReport();
            load(true);
        },

        setFilters: setFilters
    };
})();
