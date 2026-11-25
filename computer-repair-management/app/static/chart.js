const canvas = document.querySelector('#revenue');
if (canvas && typeof Chart !== 'undefined') {
  const pairs = JSON.parse(document.querySelector('#revenue-data').textContent);
  const currency = new Intl.NumberFormat('vi-VN', { style: 'currency', currency: 'VND' });
  new Chart(canvas, {
    type: 'bar',
    data: {
      labels: pairs.map(([label]) => label),
      datasets: [{ label: 'Doanh thu', data: pairs.map(([, value]) => value),
        backgroundColor: '#326ad8', borderRadius: 6 }],
    },
    options: { maintainAspectRatio: false, plugins: {
      legend: { display: false },
      tooltip: { callbacks: { label: ({ parsed }) => currency.format(parsed.y) } },
    }, scales: { y: { beginAtZero: true, ticks: { callback: (value) => currency.format(value) } } } },
  });
}