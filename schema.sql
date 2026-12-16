USE ht;

drop table if exists hotels;
drop table if exists categories;
drop table if exists users;

create table if NOT EXISTS users(
    userid varchar(255) primary key,
    password varchar(255) not null,
    firstname varchar(255) not null,
    lastname varchar(255) not null,
    mobile varchar(10) default NULL,
    role VARCHAR(255) Not null,
    reset_token varchar(255) default NULL,
    token_expiry TIMESTAMP default NULL,
    address varchar(255) default 'Not Given',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP);

create table if not exists hotels(
    hotel_id BIGINT auto_increment primary key,
    hotel_name varchar(255) not null,
    gstno varchar(20) not null,
    gst_rate decimal(5,2) not null default 0.00,
    address varchar(255) not null,
    street varchar(255) not null,
    landmark varchar(255) not null,
    city varchar(255) not null,
    state varchar(255) not null,
    pincode INT(6) not null,
    gmaplink varchar(255) default null,
    userid varchar(255) not null,
    token varchar(255) default NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    foreign key (userid) references users(userid) on delete cascade
);

create table if not exists categories(
    category_id BIGINT primary key auto_increment,
    category_name varchar(255) not null,
    marathi_name varchar(255) not null,
    icon varchar(255) not null,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
);

insert into categories (category_name, marathi_name, icon) values
('all', 'सर्व', 'fa-list'),
('nashta', 'नाश्ता', 'fa-mug-hot'),
('jevan', 'जेवण', 'fa-utensils'),
('veg', 'शाकाहारी', 'fa-seedling'),
('nonveg', 'मांसाहारी', 'fa-drumstick-bite'),
('sweet', 'गोड', 'fa-cake-candles');

drop table if exists products;
create table if not exists products(
    product_id BIGINT auto_increment primary key,
    hotel_id BIGINT not null,
    category_id BIGINT not null,
    product_name varchar(255) not null,
    marathi_name varchar(255) not null,
    calories varchar(255) default NULL,
    price decimal(10,2) not null,
    product_desc varchar(255) default NULL,
    image varchar(255) default NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    foreign key (hotel_id) references hotels(hotel_id) on delete cascade,
    foreign key (category_id) references categories(category_id) on delete cascade
);


drop table if exists orders;
create table if not exists orders(
    orderid BIGINT auto_increment primary key,
    hotel_id BIGINT not null,
    userid varchar(255) default NULL,
    table_number TINYINT UNSIGNED default NULL,
    customer_name varchar(255) default NULL,
    customer_phone varchar(15) default NULL,
    delivery_charge decimal(10,2) not null default 0.00,
    bill_id BIGINT default NULL,
    bill_status varchar(16) not null default 'open',
    payment_status varchar(16) not null default 'unpaid',
    device_id varchar(64) default NULL,
    gst_rate decimal(5,2) not null default 0.00,
    cgst decimal(10,2) not null default 0.00,
    sgst decimal(10,2) not null default 0.00,
    igst decimal(10,2) not null default 0.00,
    order_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    order_status varchar(255) default 'pending',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    foreign key (hotel_id) references hotels(hotel_id) on delete cascade,
    foreign key (userid) references users(userid) on delete cascade
);

drop table if exists order_items;
create table if not exists order_items(
    order_item_id BIGINT auto_increment primary key,
    orderid BIGINT not null,
    product_id BIGINT not null,
    quantity INT not null,
    price decimal(10,2) not null,
    igst decimal(10,2) default NULL,
    cgst decimal(10,2) default NULL,
    sgst decimal(10,2) default NULL,
    other_charges decimal(10,2) default NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    foreign key (orderid) references orders(orderid) on delete cascade,
    foreign key (product_id) references products(product_id) on delete cascade
);

drop table if exists ratings;
create table if not exists ratings(
    rating_id BIGINT auto_increment primary key,
    hotel_id BIGINT not null,
    product_id BIGINT not null,
    userid varchar(255) not null,
    rating INT not null,
    review varchar(255) default NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    foreign key (hotel_id) references hotels(hotel_id) on delete cascade,
    foreign key (userid) references users(userid) on delete cascade,
    foreign key (product_id) references products(product_id) on delete cascade
);

drop table if exists hotel_ratings;
create table if not exists hotel_ratings(
    hotel_rating_id BIGINT auto_increment primary key,
    hotel_id BIGINT not null,
    userid varchar(255) not null,
    rating INT not null,
    review varchar(255) default NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    foreign key (hotel_id) references hotels(hotel_id) on delete cascade,
    foreign key (userid) references users(userid) on delete cascade
);

show tables;

-- Rooms table
CREATE TABLE IF NOT EXISTS rooms (
  room_id BIGINT AUTO_INCREMENT PRIMARY KEY,
  hotel_id BIGINT NOT NULL,
  room_number VARCHAR(20) NOT NULL,
  room_type ENUM('standard','deluxe','suite','other') DEFAULT 'standard',
  price_per_night DECIMAL(10,2) NOT NULL,
  capacity INT NOT NULL DEFAULT 2,
  floor VARCHAR(10) DEFAULT NULL,
  room_desc VARCHAR(255) DEFAULT NULL,
  status ENUM('available','occupied','cleaning') DEFAULT 'available',
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  UNIQUE KEY unique_hotel_room (hotel_id, room_number),
  FOREIGN KEY (hotel_id) REFERENCES hotels(hotel_id) ON DELETE CASCADE
);

-- Room bookings table
CREATE TABLE IF NOT EXISTS room_bookings (
  booking_id BIGINT AUTO_INCREMENT PRIMARY KEY,
  room_id BIGINT NOT NULL,
  hotel_id BIGINT NOT NULL,
  customer_name VARCHAR(100) NOT NULL,
  customer_phone VARCHAR(20) NOT NULL,
  customer_email VARCHAR(100) DEFAULT NULL,
  id_type ENUM('aadhar','pan','driving_license') NOT NULL,
  id_number VARCHAR(30) NOT NULL,
  check_in_date DATE NOT NULL,
  check_out_date DATE NOT NULL,
  total_amount DECIMAL(10,2) NOT NULL DEFAULT 0,
  booking_status ENUM('active','completed','cancelled') DEFAULT 'active',
  notes VARCHAR(255) DEFAULT NULL,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  FOREIGN KEY (room_id) REFERENCES rooms(room_id) ON DELETE CASCADE
);

ALTER TABLE room_bookings
    ADD COLUMN payment_status varchar(16) NOT NULL DEFAULT 'unpaid';

ALTER TABLE orders
    ADD COLUMN payment_status varchar(16) NOT NULL DEFAULT 'unpaid';

ALTER TABLE orders
    ADD COLUMN bill_id BIGINT DEFAULT NULL,
    ADD COLUMN bill_status varchar(16) NOT NULL DEFAULT 'open',
    ADD COLUMN device_id varchar(64) DEFAULT NULL;

UPDATE orders
SET bill_id = orderid
WHERE bill_id IS NULL;

ALTER TABLE hotels
    ADD COLUMN gst_rate decimal(5,2) NOT NULL DEFAULT 0.00;

ALTER TABLE orders
    ADD COLUMN gst_rate decimal(5,2) NOT NULL DEFAULT 0.00,
    ADD COLUMN cgst decimal(10,2) NOT NULL DEFAULT 0.00,
    ADD COLUMN sgst decimal(10,2) NOT NULL DEFAULT 0.00,
    ADD COLUMN igst decimal(10,2) NOT NULL DEFAULT 0.00;

ALTER TABLE orders
    MODIFY COLUMN userid varchar(255) DEFAULT NULL,
    ADD COLUMN table_number TINYINT UNSIGNED DEFAULT NULL,
    ADD COLUMN customer_name varchar(255) DEFAULT NULL,
    ADD COLUMN customer_phone varchar(15) DEFAULT NULL,
    ADD COLUMN delivery_charge decimal(10,2) NOT NULL DEFAULT 0.00;
